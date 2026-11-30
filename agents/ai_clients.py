"""Small, dependency-free AI client helpers with bounded retries and model fallback.

Every function returns None (never raises) when a provider is unavailable so callers
can fall back to the next tier. No secret is ever printed.
"""
import base64
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
RETRY_CODES = (408, 429, 500, 502, 503, 504)
SKIP_CODES = (400, 401, 403, 404, 410)


def gemini_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _catalogue():
    key = gemini_key()
    if not key:
        return []
    request = urllib.request.Request(GEMINI_BASE + "/models?pageSize=200", headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        print(f"Gemini model catalogue unavailable: {exc}")
        return []
    return [
        (str(item.get("name", "")).removeprefix("models/"), item.get("supportedGenerationMethods", []))
        for item in data.get("models", [])
    ]


def text_model_candidates(limit=12):
    """Current text-capable Gemini pool, ordered by configured priority then live catalogue."""
    preferred = [
        os.getenv("GEMINI_VISION_MODEL", ""),
        os.getenv("GEMINI_TEXT_MODEL", "gemini-4-hydrogen"),
        os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash"),
        os.getenv("GEMINI_TERTIARY_MODEL", "gemini-3.5-flash-lite"),
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-4-argon",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.1-pro-preview",
        "gemini-3.1-flash-lite",
    ]
    configured = [x.strip() for x in os.getenv("GEMINI_MODEL_POOL", "").split(",") if x.strip()]
    blocked = ("image", "audio", "live", "transcrib", "tts", "embedding", "veo", "robotics", "computer-use", "imagen")
    found = [n for n, m in _catalogue()
             if n.startswith("gemini-") and "generateContent" in m and not any(t in n.lower() for t in blocked)]
    return list(dict.fromkeys([p for p in preferred if p] + configured + found))[:limit]


def image_model_candidates(limit=4):
    """Gemini image-output models (reference-image editing) exposed to this key."""
    configured = [x.strip() for x in os.getenv("GEMINI_IMAGE_MODELS", "").split(",") if x.strip()]
    found = [n for n, m in _catalogue()
             if n.startswith("gemini-") and "generateContent" in m and "image" in n.lower()
             and not any(t in n.lower() for t in ("embedding", "veo", "tts", "audio", "live"))]
    # Prefer newer flash image models first, then pro image models.
    found.sort(key=lambda n: (("pro" in n), n))
    return list(dict.fromkeys(configured + found))[:limit]


def _image_part(path):
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(path.read_bytes()).decode("ascii")}}


def _post_json(url, body, headers, timeout):
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def gemini_generate(prompt, image_paths=(), json_mode=False, max_tokens=3000, temperature=0.2,
                    models=None, timeout=60, attempts=2, tools=None):
    """Return text (or parsed JSON when json_mode) from the first working Gemini model."""
    key = gemini_key()
    if not key:
        return None
    parts = [{"text": prompt}] + [_image_part(p) for p in image_paths]
    config = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_mode:
        config["responseMimeType"] = "application/json"
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}
    if tools:
        body["tools"] = tools
        config.pop("responseMimeType", None)  # JSON mime type is not allowed together with search tools
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    for model in (models or text_model_candidates()):
        for attempt in range(attempts):
            try:
                result = _post_json(f"{GEMINI_BASE}/models/{model}:generateContent", body, headers, timeout)
                content = result.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "\n".join(p.get("text", "") for p in content if p.get("text")).strip()
                if not text:
                    break
                if json_mode:
                    try:
                        return json.loads(text)
                    except json.JSONDecodeError:
                        break
                return text
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200]
                if exc.code in SKIP_CODES:
                    print(f"Gemini {model}: HTTP {exc.code}, skipping model.")
                    break
                if exc.code in RETRY_CODES and attempt + 1 < attempts:
                    time.sleep(6 * (attempt + 1))
                    continue
                print(f"Gemini {model}: HTTP {exc.code} {detail}")
                break
            except (TimeoutError, OSError) as exc:
                print(f"Gemini {model}: network/timeout {exc}")
                break
    return None


def gemini_image(prompt, reference_paths, models=None, timeout=120):
    """Reference-guided image generation/editing. Returns (bytes, model) or (None, None)."""
    key = gemini_key()
    if not key:
        return None, None
    parts = [{"text": prompt}] + [_image_part(p) for p in reference_paths]
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "temperature": 0.4}}
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    for model in (models or image_model_candidates()):
        try:
            result = _post_json(f"{GEMINI_BASE}/models/{model}:generateContent", body, headers, timeout)
        except urllib.error.HTTPError as exc:
            print(f"Gemini image model {model}: HTTP {exc.code}; trying next.")
            continue
        except (TimeoutError, OSError) as exc:
            print(f"Gemini image model {model}: {exc}; trying next.")
            continue
        for candidate in result.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    return base64.b64decode(inline["data"]), model
    return None, None


def _multipart(fields, files):
    boundary = "----CC" + uuid.uuid4().hex
    body = bytearray()
    for name, value in fields.items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, (filename, data, mime) in files.items():
        body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                     f"Content-Type: {mime}\r\n\r\n").encode())
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def cloudflare_flux(prompt, reference_images=(), width=1024, height=1024, models=None, timeout=240):
    """FLUX.2 via Workers AI. reference_images are (name, png_bytes) up to 512x512 each.

    Returns (image_bytes, model) or (None, None). Falls back to text-only FLUX.1 schnell
    when no reference image is supplied.
    """
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account or not token:
        return None, None
    base = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/"
    auth = {"Authorization": "Bearer " + token}

    def decode(response):
        raw = response.read()
        if response.headers.get("Content-Type", "").startswith("image/"):
            return raw
        data = json.loads(raw.decode("utf-8"))
        image = (data.get("result") or {}).get("image")
        return base64.b64decode(image) if image else None

    flux2 = models or [os.getenv("CLOUDFLARE_FLUX2_MODEL", "@cf/black-forest-labs/flux-2-klein-9b"),
                       "@cf/black-forest-labs/flux-2-klein-4b", "@cf/black-forest-labs/flux-2-dev"]
    for model in dict.fromkeys(flux2):
        files = {f"input_image_{i}": (name, data, "image/png") for i, (name, data) in enumerate(list(reference_images)[:4])}
        body, content_type = _multipart({"prompt": prompt, "width": str(width), "height": str(height)}, files)
        request = urllib.request.Request(base + model, data=body, method="POST",
                                         headers={**auth, "Content-Type": content_type})
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    image = decode(response)
                if image:
                    return image, model
                break
            except urllib.error.HTTPError as exc:
                if exc.code in RETRY_CODES and attempt == 0:
                    time.sleep(8)
                    continue
                print(f"Cloudflare {model}: HTTP {exc.code}; trying next model.")
                break
            except (TimeoutError, OSError) as exc:
                print(f"Cloudflare {model}: {exc}; trying next model.")
                break
    if not reference_images:
        payload = json.dumps({"prompt": prompt, "steps": 4}).encode("utf-8")
        request = urllib.request.Request(base + "@cf/black-forest-labs/flux-1-schnell", data=payload, method="POST",
                                         headers={**auth, "Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    image = decode(response)
                if image:
                    return image, "@cf/black-forest-labs/flux-1-schnell"
                break
            except urllib.error.HTTPError as exc:
                if exc.code in RETRY_CODES and attempt < 2:
                    time.sleep(10 * (attempt + 1))
                    continue
                print(f"Cloudflare FLUX.1 schnell: HTTP {exc.code}")
                break
            except (TimeoutError, OSError) as exc:
                print(f"Cloudflare FLUX.1 schnell: {exc}")
                break
    return None, None
