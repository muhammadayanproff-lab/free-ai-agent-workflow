"""Generate three campaign images that keep the REAL product identity.

Per concept the order is:
  1. Reference-guided AI render (Gemini image model, then Cloudflare FLUX.2 with the real photo),
     accepted only if a vision check says it is the same product.
  2. Otherwise: the real product cut out of the supplier photo, placed on a new backdrop.
The report records which method produced every image. Nothing is invented.
"""
import base64
import json
import mimetypes
import os
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

import image_tools as tools
from ai_clients import cloudflare_flux, gemini_generate, gemini_image
from llm_fallback import groq_chat
from local_llm import qwen_chat

OUT = Path("generated_images")
PASS_SCORE = int(os.getenv("IDENTITY_PASS_SCORE", "8"))

CONCEPTS = [
    ("hero", "Premium studio hero shot: product centred, soft key light, clean seamless backdrop, subtle reflection."),
    ("lifestyle", "Problem-solution lifestyle scene in a realistic Pakistani home/car/office setting suited to the product's real use."),
    ("detail", "Close, confident detail shot: product large in frame, shallow depth of field, premium lighting, clean background."),
]

DESIGN_PROMPT = """You are an ecommerce art director for a Pakistan online store.
Product facts (only these are true): {facts}
Visual identity card (what the real product looks like): {identity}
Market notes: {analysis}

Create THREE scene briefs, one each for: hero, lifestyle, detail. For each return:
 "scene": a rich description of the SETTING ONLY (surface, background, lighting, mood, props that make sense),
 "backdrop_prompt": a text-to-image prompt for an EMPTY background plate with clear free space in the centre for the product (no product, no people, no text),
 "render_prompt": an instruction for a reference-image model: "Using image 0 as the exact product, ..." that places THE SAME product into the scene. It must forbid changing shape, colour, parts, logos, proportions, adding accessories, text, watermarks, extra products.
Return STRICT JSON: {{"concepts":[{{"name":"hero","scene":"...","backdrop_prompt":"...","render_prompt":"..."}}, ... 3 items]}}"""

VERIFY_PROMPT = """Image 1 is the REAL supplier product photo. Image 2 is an AI-made marketing image that must show EXACTLY the same product.
Compare shape, proportions, colours, visible parts, buttons/ports, logos/text, and included items.
Return STRICT JSON: {"identity_score": 1-10, "same_product": true/false, "differences": ["..."], "extra_or_missing_parts": ["..."], "has_text_or_watermark": true/false}
10 = indistinguishable product; 8 = same product, only lighting/angle differs; <=7 = anything changed, added or missing."""


def _design(product, identity, analysis):
    facts = {k: v for k, v in product.items() if k in ("title", "price_pkr", "category", "description", "variants")}
    prompt = DESIGN_PROMPT.format(facts=json.dumps(facts, ensure_ascii=False)[:2500],
                                  identity=json.dumps(identity, ensure_ascii=False)[:3000], analysis=analysis[:3500])
    data = gemini_generate(prompt, json_mode=True, max_tokens=3000, temperature=0.5, timeout=90)
    if not isinstance(data, dict):
        data = groq_chat(prompt, max_tokens=3000, json_mode=True)
    if not isinstance(data, dict):
        data = qwen_chat(prompt, max_tokens=1800, json_mode=True)
    items = (data or {}).get("concepts") if isinstance(data, dict) else None
    clean = []
    if isinstance(items, list) and len(items) >= 3:
        for (name, _), item in zip(CONCEPTS, items[:3]):
            if isinstance(item, dict) and all(isinstance(item.get(k), str) and len(item[k]) > 25
                                              for k in ("scene", "backdrop_prompt", "render_prompt")):
                clean.append({"name": name, **{k: item[k] for k in ("scene", "backdrop_prompt", "render_prompt")}})
    if len(clean) == 3:
        return clean, "ai"
    title = str(product.get("title") or "the product")
    fallback = [
        ("hero", "seamless light studio sweep with soft shadows", "a clean premium studio backdrop plate, soft gradient, empty centre"),
        ("lifestyle", "tidy realistic Pakistani home setting with warm daylight", "an empty tidy kitchen counter with warm window light, free space in the centre"),
        ("detail", "dark slate surface, dramatic soft side light", "an empty dark slate surface with soft side lighting, shallow depth of field, free centre"),
    ]
    return [{"name": n, "scene": s, "backdrop_prompt": b,
             "render_prompt": (f"Using image 0 as the exact product ({title}), place the same product in this scene: {s}. "
                               "Do not change its shape, colours, proportions, parts or logos. Do not add accessories, text, "
                               "watermarks or other products. Photorealistic commercial photograph.")}
            for n, s, b in fallback], "template"


def _verify(reference_path, candidate_path):
    answer = gemini_generate(VERIFY_PROMPT, image_paths=[reference_path, candidate_path], json_mode=True,
                             max_tokens=800, timeout=60)
    if not isinstance(answer, dict):
        answer = groq_chat(VERIFY_PROMPT, max_tokens=800, json_mode=True, image_paths=[reference_path, candidate_path])
    if not isinstance(answer, dict):
        return None
    try:
        score = int(answer.get("identity_score", 0))
    except (TypeError, ValueError):
        score = 0
    answer["identity_score"] = score
    return answer


def qwen_image_generate(prompt, reference_path, timeout=600):
    """Generate/edit with Qwen-Image 3.0 through Alibaba Model Studio; optional provider."""
    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    api_base = os.getenv("DASHSCOPE_API_BASE", "").strip().rstrip("/")
    if not api_key or not api_base:
        return None, None
    mime, _ = mimetypes.guess_type(str(reference_path))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(Path(reference_path).read_bytes()).decode("ascii")
    payload = {
        "model": os.getenv("QWEN_IMAGE_MODEL", "qwen-image-3.0-pro"),
        "input": {"messages": [{"role": "user", "content": [
            {"image": f"data:{mime};base64,{encoded}"},
            {"text": prompt}
        ]}]},
        "parameters": {"prompt_extend": True, "watermark": False, "size": "1024*1280"}
    }
    request = urllib.request.Request(
        api_base + "/services/aigc/multimodal-generation/generation",
        data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        image_url = result["output"]["choices"][0]["message"]["content"][0]["image"]
        with urllib.request.urlopen(image_url, timeout=timeout) as response:
            image_bytes = response.read()
        return image_bytes, payload["model"]
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, ValueError) as exc:
        print(f"Qwen image generation unavailable: {exc}")
        return None, None


def stable_diffusion_cpp_edit(prompt, reference_path, timeout=900):
    """Use a self-hosted stable-diffusion.cpp OpenAI-compatible image-edit endpoint."""
    base = os.getenv("SDCPP_BASE_URL", "").strip().rstrip("/")
    if not base:
        return None, None
    boundary = "----clickcollectsdcppboundary"
    mime, _ = mimetypes.guess_type(str(reference_path))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    fields = [("prompt", prompt), ("size", "1024x1280"), ("output_format", "png")]
    chunks = []
    for name, value in fields:
        chunks.extend([f"--{boundary}\\r\\n".encode(), f'Content-Disposition: form-data; name="{name}"\\r\\n\\r\\n'.encode(),
                       value.encode(), b"\\r\\n"])
    filename = Path(reference_path).name
    chunks.extend([f"--{boundary}\\r\\n".encode(),
                   f'Content-Disposition: form-data; name="image[]"; filename="{filename}"\\r\\n'.encode(),
                   f"Content-Type: {mime}\\r\\n\\r\\n".encode(), Path(reference_path).read_bytes(), b"\\r\\n",
                   f"--{boundary}--\\r\\n".encode()])
    request = urllib.request.Request(base + "/v1/images/edits", data=b"".join(chunks), method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        encoded = result["data"][0]["b64_json"]
        return base64.b64decode(encoded), "stable-diffusion.cpp"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, ValueError) as exc:
        print(f"Self-hosted stable-diffusion.cpp unavailable: {exc}")
        return None, None


def _generative(concept, reference_512, reference_full, work_path):
    """Try reference-guided AI renders. Returns (path, method, verification) or (None, ..., None)."""
    prompt = concept["render_prompt"] + (" Output a photorealistic 4:5 portrait commercial photograph. "
                                         "No text, no watermark, no price tags, no extra products.")
    attempts = []
    data, model = gemini_image(prompt.replace("image 0", "the attached real product photo"), [reference_full])
    if data:
        attempts.append((data, f"gemini-image:{model}"))
    data, model = qwen_image_generate(prompt.replace("image 0", "the attached real product photo"), reference_full)
    if data:
        attempts.append((data, f"qwen-image:{model}"))
    data, model = stable_diffusion_cpp_edit(prompt, reference_full)
    if data:
        attempts.append((data, model))
    refs = [("reference.png", Path(reference_512).read_bytes())]
    data, model = cloudflare_flux(prompt, refs, width=1024, height=1280)
    if data:
        attempts.append((data, f"cloudflare:{model}"))
    for data, method in attempts:
        work_path.write_bytes(data)
        try:
            Image.open(work_path).verify()
        except Exception:
            continue
        verdict = _verify(reference_full, work_path)
        if verdict is None:
            return work_path, method, None  # generated but unverifiable
        if verdict["identity_score"] >= PASS_SCORE and verdict.get("same_product") and not verdict.get("has_text_or_watermark"):
            return work_path, method, verdict
        print(f"Rejected {method} render (identity {verdict['identity_score']}): {verdict.get('differences')}")
    return None, "", None


def _backdrop(concept, colour):
    data, model = cloudflare_flux(concept["backdrop_prompt"] + " Empty background plate, no objects in the centre, no text.",
                                  (), width=1024, height=1280)
    if data:
        path = OUT / f"_backdrop_{concept['name']}.png"
        path.write_bytes(data)
        try:
            return tools.fit_cover(Image.open(path)), f"ai-backdrop:{model}"
        except Exception:
            pass
    if concept["name"] == "hero":
        return tools.gradient_backdrop(), "procedural-studio"
    return tools.tinted_backdrop(colour), "procedural-tinted"


def main():
    product = json.loads(Path("product_data/product.json").read_text(encoding="utf-8"))
    identity = json.loads(Path("product_data/identity.json").read_text(encoding="utf-8"))
    reference = json.loads(Path("product_data/reference.json").read_text(encoding="utf-8"))
    analysis = Path("market_analysis/market_analysis.md").read_text(encoding="utf-8")
    OUT.mkdir(exist_ok=True)

    concepts, design_source = _design(product, identity, analysis)
    (OUT / "image_prompts.json").write_text(json.dumps(concepts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    original = tools.load_image(reference["primary_copy"])
    product_cut, cut_method, cut_ok = tools.cutout(original)
    colour = tools.dominant_colour(product_cut)
    report = {"design_source": design_source, "cutout_method": cut_method, "cutout_ok": cut_ok,
              "identity_pass_score": PASS_SCORE, "images": []}

    for index, concept in enumerate(concepts, 1):
        final_path = OUT / f"concept_{index:02d}.jpg"
        work = OUT / f"_render_{index:02d}.png"
        entry = {"file": str(final_path), "concept": concept["name"]}
        path, method, verdict = _generative(concept, reference["reference_512"], reference["primary_copy"], work)
        if path is not None and verdict is not None:
            tools.save_jpeg(Image.open(path), final_path)
            entry.update({"method": method, "identity_verified": True, "identity_score": verdict["identity_score"]})
        else:
            if path is not None:  # generated but could not be verified: keep as an extra, never as the campaign image
                extra = OUT / f"extra_unverified_{index:02d}.jpg"
                tools.save_jpeg(Image.open(path), extra)
                entry["unverified_extra"] = str(extra)
            backdrop, backdrop_method = _backdrop(concept, colour)
            if cut_ok:
                width_frac, centre = {"hero": (0.70, (0.5, 0.56)), "lifestyle": (0.60, (0.5, 0.66)),
                                      "detail": (0.90, (0.5, 0.56))}[concept["name"]]
                image = tools.composite(product_cut, backdrop, width_frac=width_frac, centre=centre,
                                        reflection=(concept["name"] != "lifestyle"))
                tools.save_jpeg(image, final_path)
                entry.update({"method": f"real-photo-composite+{backdrop_method}", "identity_verified": True,
                              "identity_score": 10,
                              "note": "Exact pixels of the supplier photo placed on a new backdrop."})
            else:
                # Cut-out failed: ship the untouched supplier photo on a neutral plate rather than risk a wrong product.
                plate = tools.gradient_backdrop()
                photo = tools.flatten_on(original)
                photo.thumbnail((int(plate.width * 0.9), int(plate.height * 0.8)))
                plate.paste(photo, ((plate.width - photo.width) // 2, (plate.height - photo.height) // 2))
                tools.save_jpeg(plate, final_path)
                entry.update({"method": "original-photo-on-plate", "identity_verified": True, "identity_score": 10,
                              "note": "Automatic cut-out failed; the untouched supplier photo is shown."})
        report["images"].append(entry)
        print(f"Concept {index} ({concept['name']}): {entry['method']}")
        if work.exists():
            work.unlink()
    for leftover in OUT.glob("_backdrop_*.png"):
        leftover.unlink()
    (OUT / "image_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Three identity-checked campaign images ready. Original supplier photos remain preserved.")


if __name__ == "__main__":
    main()
