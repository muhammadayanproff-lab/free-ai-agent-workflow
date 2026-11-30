"""Write one professional 12-second 9:16 video brief that keeps the real product identity.

Output files keep the original contract:
  video_prompt_output/image_analysis_and_video_prompt.md  (contains "ONE FINAL VIDEO PROMPT")
  video_prompt_output/video_prompt.txt                    (text after that marker)
"""
import json
import os
import re
from pathlib import Path

from ai_clients import gemini_generate
from llm_fallback import groq_chat
from local_llm import qwen_chat

IMAGES_DIR = Path(os.getenv("PRODUCT_IMAGES_DIR", "source_product_images"))
EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MARKER = "ONE FINAL VIDEO PROMPT"

DIRECTOR_PROMPT = """You are a senior commercial director and AI-video prompt engineer for Click & Collect, a Pakistan online store.
Write a prompt that will be pasted into an image-to-video / reference-to-video generator (Veo, Kling, Runway, Hailuo, Pika, Sora-class tools).
The person will ALSO upload the real product reference photo, so the prompt must tell the generator to treat that photo as the exact product.

VERIFIED LISTING DATA:
{details}

PRODUCT IDENTITY CARD (visually confirmed; this is the law):
{identity}

Return exactly this layout, in plain text, no markdown tables:

IMAGE ANALYSIS:
(5-8 short lines: confirmed visible shape, proportions, colours, parts, controls, included items; then "UNCERTAIN:" line for anything not visible)

{marker}:
TOOL SETUP: reference-image mode, attach the product photo as the first/only reference and start frame; 9:16 vertical 1080x1920; 12 seconds; 24 fps; photoreal commercial; no on-screen text.
PRODUCT IDENTITY LOCK: one dense paragraph restating exact silhouette, proportions, colours (and where), parts, controls, finish and distinctive details taken from the identity card, plus the rule that the product must look identical to the reference photo in every frame: no morphing, resizing, recolouring, added or removed parts, extra copies, or changed logos.
STYLE & LOOK: cinematic premium product commercial; name the lighting setup, colour palette (derived from the product), lens (e.g. 50mm/85mm macro), depth of field, surface/backdrop; keep it clean and uncluttered.
SHOT LIST: 5 timecoded beats covering 0.0-12.0 seconds, written like "0.0-2.0 s". Each beat: time range, camera move and speed, framing, what the product does or what is shown, lighting change. Beat 1 hooks in the first 1.5 seconds. Demonstrate real use ONLY if clearly supported by the listing/photos; otherwise show the product alone with elegant camera motion and light play. Final beat is a stable hero shot with space around the product.
MOTION & PACING: smooth, physically plausible motion, subtle speed ramps, no jump cuts that distort the product.
NEGATIVE PROMPT: a comma-separated list: morphing, warped geometry, extra parts, duplicated product, wrong colours, redesigned shape, changed logo, melted edges, text, subtitles, watermark, captions, price tags, brand logos not on the product, extra fingers, flicker, low resolution, blur, oversaturated.
SHORT VERSION (under 700 characters, for tools with a small prompt box): the same idea compressed, still starting with the identity lock.

Never invent features, claims, certifications, specs, materials, sizes, COD or prices. Do not mention competitors."""


def _list(value):
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [str(value).strip()] if value else []


def _identity_lock(product, identity):
    title = " ".join(str(product.get("title") or identity.get("product_type") or "the supplied product").split())[:160]
    bits = []
    if identity.get("silhouette"):
        bits.append(f"silhouette: {identity['silhouette']}")
    if identity.get("colors"):
        bits.append("colours: " + "; ".join(_list(identity["colors"])))
    if identity.get("visible_parts"):
        bits.append("parts: " + ", ".join(_list(identity["visible_parts"])))
    if identity.get("controls_or_ports"):
        bits.append("controls/ports: " + ", ".join(_list(identity["controls_or_ports"])))
    if identity.get("visible_materials_finish"):
        bits.append(f"finish: {identity['visible_materials_finish']}")
    if identity.get("distinctive_details"):
        bits.append("must keep: " + "; ".join(_list(identity["distinctive_details"])))
    detail = ". ".join(bits) if bits else "exactly as shown in the reference photo"
    return (f"The product is \"{title}\" and it is the exact item in the attached reference photo ({detail}). "
            "It must look identical to the reference in every frame: same shape, proportions, colours, parts and logos; "
            "no morphing, resizing, recolouring, extra or missing parts, duplicates or redesign.")


def _identity_analysis(identity, product):
    lines = []
    for label, key in (("Product", "product_type"), ("Silhouette", "silhouette"), ("Colours", "colors"),
                       ("Visible parts", "visible_parts"), ("Controls/ports", "controls_or_ports"),
                       ("Finish", "visible_materials_finish"), ("Included items", "included_items_visible"),
                       ("Distinctive details", "distinctive_details")):
        value = identity.get(key)
        if value:
            lines.append(f"- {label}: {'; '.join(_list(value))}")
    uncertain = _list(identity.get("uncertain_attributes"))
    lines.append("- UNCERTAIN: " + ("; ".join(uncertain) if uncertain
                                    else "size, capacity, power, material and function are not verified from photos"))
    if identity.get("analysis_method") == "unavailable":
        lines.append("- Note: automated photo analysis was unavailable. The owner must compare the video with the real photo.")
    return "\n".join(lines)


def build_template_prompt(product, identity):
    """Deterministic professional brief used when no AI provider is available."""
    lock = _identity_lock(product, identity)
    rules = "; ".join(_list(identity.get("do_not_change"))) or "keep the exact product from the reference photo"
    main = f"""TOOL SETUP: reference-image mode. Attach the real product photo as the first and only reference and as the start frame. 9:16 vertical, 1080x1920, 12 seconds, 24 fps, photorealistic commercial, no on-screen text.

PRODUCT IDENTITY LOCK: {lock} Extra rules: {rules}.

STYLE & LOOK: premium cinematic product commercial. Soft large key light from front-left with a gentle rim light from behind, neutral clean seamless backdrop with a subtle gradient, restrained colour palette taken from the product's own colours, 85mm lens look, shallow depth of field, crisp focus on the product, realistic contact shadow on a glossy-matte surface. Uncluttered frame.

SHOT LIST:
0.0-2.0 s  HOOK: tight macro push-in on the product's most distinctive visible detail, light sweeping across the surface, then pull back to reveal the full product centred.
2.0-5.0 s  SLOW ORBIT: smooth 60-degree camera orbit at constant speed around the product at eye level, light glints travelling along its edges.
5.0-8.0 s  DETAIL: gentle low-angle dolly with a shallow rack focus between two clearly visible features of the real product, no new parts introduced.
8.0-10.5 s  CONTEXT: product stays fixed in place while soft light shifts in warmth, subtle floating dust particles in the background for depth. Show real use only if the listing clearly supports it; otherwise keep the product alone.
10.5-12.0 s  HERO: camera settles into a stable straight-on hero shot with generous space around the product, tiny slow push-in, held for the final beat.

MOTION & PACING: smooth physically plausible motion, subtle speed ramps, no whip cuts, no distortion of the product between frames.

NEGATIVE PROMPT: morphing, warped geometry, extra parts, duplicated product, wrong colours, redesigned shape, changed logo, melted edges, text, subtitles, watermark, captions, price tags, invented brand logos, extra fingers, flicker, low resolution, blur, oversaturated colours.

SHORT VERSION: Reference-image video, 9:16, 12s. {lock[:330]} Premium studio commercial, soft key and rim light, slow macro push-in, 60-degree orbit, detail rack focus, final stable hero shot. No text, no watermark, no extra parts."""
    return f"IMAGE ANALYSIS:\n{_identity_analysis(identity, product)}\n\n{MARKER}:\n{main}"


def validate(text):
    """A usable brief has both sections, identity lock, 9:16, timecodes and a negative prompt."""
    upper = text.upper()
    if "IMAGE ANALYSIS" not in upper or MARKER not in upper:
        return False
    body = text.split(MARKER, 1)[-1]
    timecodes = re.findall(r"\b\d+(?:\.\d+)?\s*(?:-|–|to)\s*\d+(?:\.\d+)?\s*s", body, re.I)
    return (len(body) >= 900 and "9:16" in body and "IDENTITY LOCK" in body.upper()
            and "NEGATIVE PROMPT" in body.upper() and len(timecodes) >= 4)


def _ai_prompt(product, identity, images):
    details = {k: v for k, v in product.items() if k in ("title", "price_pkr", "category", "description", "variants", "brand")}
    prompt = DIRECTOR_PROMPT.format(details=json.dumps(details, ensure_ascii=False)[:2500],
                                    identity=json.dumps(identity, ensure_ascii=False)[:3500], marker=MARKER)
    answer = gemini_generate(prompt, image_paths=images[:4], max_tokens=4200, temperature=0.35, timeout=120)
    if isinstance(answer, str) and validate(answer):
        return answer, "gemini-vision"
    answer = groq_chat(prompt, max_tokens=4200, image_paths=images[:2])
    if isinstance(answer, str) and validate(answer):
        return answer, "groq-vision"
    answer = qwen_chat("You cannot see photos; rely only on the identity card.\n" + prompt, max_tokens=2000)
    if isinstance(answer, str) and validate(answer):
        return answer, "local-qwen-text"
    return None, ""


def main():
    product_file = Path("product_data/product.json")
    if not product_file.exists():
        raise RuntimeError("Run product preparation first; product_data/product.json is missing.")
    product = json.loads(product_file.read_text(encoding="utf-8"))
    identity_file = Path("product_data/identity.json")
    identity = json.loads(identity_file.read_text(encoding="utf-8")) if identity_file.exists() else {}
    if not IMAGES_DIR.is_dir():
        raise RuntimeError(f"Product image folder not found: {IMAGES_DIR}")
    images = sorted(p for p in IMAGES_DIR.iterdir() if p.suffix.lower() in EXTS)
    if not images:
        raise RuntimeError("No original product images found.")
    primary = Path("product_data/reference_primary.jpg")
    ordered = ([primary] if primary.exists() else []) + images
    report, method = _ai_prompt(product, identity, ordered)
    if report is None:
        print("AI providers unavailable or returned a weak brief; using the deterministic professional template.")
        report, method = build_template_prompt(product, identity), "deterministic-template"
    reference_note = ("\n\nREFERENCE IMAGE: upload the reference photo from this issue (also saved as "
                      "product_data/reference_primary.jpg) to the video tool as the reference / start frame. "
                      "Do not use text-to-video without it.")
    out = Path("video_prompt_output")
    out.mkdir(exist_ok=True)
    (out / "image_analysis_and_video_prompt.md").write_text(
        "# Product Image Analysis & Professional Video Prompt\n\n" + report + reference_note
        + f"\n\n<!-- generated_by: {method} -->\n", encoding="utf-8")
    (out / "video_prompt.txt").write_text(report.split(MARKER, 1)[-1].lstrip(": \n").strip() + "\n", encoding="utf-8")
    print(f"Professional video prompt written ({method}). No video rendering was run.")


if __name__ == "__main__":
    main()
