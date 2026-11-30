"""Choose the best real reference photo and write a product identity card.

Runs right after prepare_product.py. Images that show other products (for example
"recommended items" scraped from the page) are moved out of source_product_images so
later steps only ever see the real product.
"""
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from ai_clients import gemini_generate
from llm_fallback import groq_chat

SOURCE = Path("source_product_images")
EXCLUDED = Path("source_product_images_excluded")
OUT = Path("product_data")
MIN_SIDE = 220
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _metrics(path):
    try:
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    except Exception:
        return None
    width, height = image.size
    if min(width, height) < MIN_SIDE:
        return None
    small = np.asarray(ImageOps.fit(image, (96, 96)), dtype=np.float32)
    border = np.concatenate([small[0], small[-1], small[:, 0], small[:, -1]])
    border_spread = float(border.std(axis=0).mean())          # low = clean background
    gray = small.mean(axis=2)
    sharp = float(np.abs(np.diff(gray, axis=0)).mean() + np.abs(np.diff(gray, axis=1)).mean())
    aspect = width / float(height)
    score = (min(min(width, height), 1200) / 1200.0) * 3.0
    score += max(0.0, 2.0 - border_spread / 25.0)                # clean background
    score += min(sharp, 12.0) / 6.0
    score -= abs(aspect - 1.0) * 1.2                             # prefer near-square product shots
    return {"path": str(path), "width": width, "height": height, "score": round(score, 3),
            "border_spread": round(border_spread, 2)}


def rank_images(paths):
    rows = [m for m in (_metrics(p) for p in paths) if m]
    return sorted(rows, key=lambda row: -row["score"])


PROMPT = """You are a product photographer and QA inspector for a Pakistan ecommerce store.
The numbered photos below were scraped from ONE supplier product page, but some may show OTHER products
(recommended items, banners, logos, lifestyle collages, size charts). Product title: {title}

Return STRICT JSON only:
{{
 "main_product_matches_title": true/false,
 "primary_index": <1-based index of the single best clean photo of the real product: whole product visible, sharp, plain or simple background, no text overlays, no collage>,
 "usable_indexes": [<indexes that show the SAME real product>],
 "excluded_indexes": [<indexes showing other products, banners, logos, charts, collages or unusable photos>],
 "identity": {{
   "product_type": "plain-language name of what it is",
   "silhouette": "overall shape and proportions (e.g. tall cylinder, ratio roughly 1:3)",
   "colors": ["exact visible colours and where each appears"],
   "visible_parts": ["every visible component: body, lid, nozzle, handle, buttons, cable, ring light..."],
   "controls_or_ports": ["buttons, switches, ports, displays that are clearly visible"],
   "visible_materials_finish": "only what can be SEEN (matte plastic, glossy, metal-look, transparent)...",
   "included_items_visible": ["items clearly shown with it"],
   "distinctive_details": ["unique visual details that must never change"],
   "visible_text_or_logos": ["any printed text/logo on the product itself, or empty"],
   "uncertain_attributes": ["things that cannot be confirmed from photos: size, capacity, power, material, function"],
   "do_not_change": ["short rules the image/video generator must obey to keep this exact product"]
 }}
}}
Never invent anything that is not visible. If unsure, put it in uncertain_attributes."""


def _ask_vision(paths, title):
    prompt = PROMPT.format(title=title or "unknown") + "\n\nPhotos are provided in order 1.." + str(len(paths))
    result = gemini_generate(prompt, image_paths=paths, json_mode=True, max_tokens=2500, timeout=90)
    if isinstance(result, dict) and result.get("primary_index"):
        return result, "gemini-vision"
    fallback = groq_chat(prompt, max_tokens=2500, json_mode=True, image_paths=paths)
    if isinstance(fallback, dict) and fallback.get("primary_index"):
        return fallback, "groq-vision"
    return None, "unavailable"


def _int_list(values, upper):
    result = []
    for value in values or []:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= number <= upper and number not in result:
            result.append(number)
    return result


def main():
    product = json.loads((OUT / "product.json").read_text(encoding="utf-8"))
    title = str(product.get("title", ""))
    all_images = sorted(p for p in SOURCE.iterdir() if p.suffix.lower() in EXTS)
    ranked = rank_images(all_images)
    if not ranked:
        raise RuntimeError("No usable product photo (all downloaded images were missing or too small).")
    ranked_names = {Path(row["path"]).name for row in ranked}
    unusable = [p for p in all_images if p.name not in ranked_names]
    if unusable:
        EXCLUDED.mkdir(exist_ok=True)
        for path in unusable:
            shutil.move(str(path), str(EXCLUDED / path.name))
        print("Moved tiny/corrupt images aside: " + ", ".join(p.name for p in unusable))
    # Show the vision model at most 6 photos, best heuristic scores first.
    candidates = [Path(row["path"]) for row in ranked[:6]]
    answer, method = _ask_vision(candidates, title)

    primary = candidates[0]
    usable = list(candidates)
    excluded = []
    identity = {}
    if answer:
        primary_idx = _int_list([answer.get("primary_index")], len(candidates))
        usable_idx = _int_list(answer.get("usable_indexes"), len(candidates))
        excluded_idx = _int_list(answer.get("excluded_indexes"), len(candidates))
        if primary_idx:
            primary = candidates[primary_idx[0] - 1]
        if usable_idx:
            usable = [candidates[i - 1] for i in usable_idx]
            excluded = [candidates[i - 1] for i in excluded_idx if (i not in usable_idx)]
            if primary not in usable:
                usable.insert(0, primary)
        identity = answer.get("identity") or {}
        if answer.get("main_product_matches_title") is False:
            identity.setdefault("uncertain_attributes", []).append(
                "Photos may not match the listing title; owner must verify the real product visually.")
    # Keep the ranked-out remainder untouched so the originals stay available.
    excluded_paths = {p for p in excluded if p != primary}
    if excluded_paths:
        EXCLUDED.mkdir(exist_ok=True)
        for path in excluded_paths:
            shutil.move(str(path), str(EXCLUDED / path.name))
        print("Moved non-product photos aside: " + ", ".join(p.name for p in excluded_paths))

    OUT.mkdir(exist_ok=True)
    image = ImageOps.exif_transpose(Image.open(primary)).convert("RGB")
    longest = max(image.size)
    if longest > 1600:
        image = image.resize((round(image.width * 1600 / longest), round(image.height * 1600 / longest)), Image.LANCZOS)
    image.save(OUT / "reference_primary.jpg", "JPEG", quality=94, optimize=True)
    small = image.copy()
    small.thumbnail((512, 512), Image.LANCZOS)
    small.save(OUT / "reference_512.png", "PNG")

    if not identity:
        identity = {
            "product_type": title,
            "uncertain_attributes": ["Automated visual analysis was unavailable; every visible detail must be verified by the owner."],
            "do_not_change": ["Keep the exact shape, colours and parts shown in the reference photo."],
        }
    identity["analysis_method"] = method
    reference = {
        "primary": str(primary), "primary_copy": str(OUT / "reference_primary.jpg"),
        "reference_512": str(OUT / "reference_512.png"),
        "usable": [str(p) for p in usable if p not in excluded_paths],
        "excluded": [str(EXCLUDED / p.name) for p in excluded_paths],
        "method": method, "ranking": ranked,
    }
    (OUT / "reference.json").write_text(json.dumps(reference, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "identity.json").write_text(json.dumps(identity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Reference photo: {primary.name} ({method}). Usable photos: {len(reference['usable'])}.")


if __name__ == "__main__":
    main()
