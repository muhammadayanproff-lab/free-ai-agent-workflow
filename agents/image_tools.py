"""Identity-preserving image helpers for Click & Collect campaigns.

The real supplier photo is the source of truth. These helpers cut the real product
out of its photo and place those exact pixels on a new backdrop, so shape, colour
and details cannot be changed by a generative model.
"""
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

CANVAS = (1080, 1350)  # 4:5, valid for Instagram feed and Facebook
_SESSION = {}


def load_image(path):
    image = Image.open(path)
    image = ImageOps.exif_transpose(image)
    return image.convert("RGBA")


def flatten_on(image, colour=(255, 255, 255)):
    base = Image.new("RGB", image.size, colour)
    base.paste(image, mask=image.getchannel("A"))
    return base


def resize_max(image, longest):
    width, height = image.size
    scale = longest / float(max(width, height))
    if scale >= 1:
        return image.copy()
    return image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.LANCZOS)


def to_bytes(image, fmt="PNG", quality=92):
    buffer = io.BytesIO()
    if fmt.upper() in ("JPG", "JPEG"):
        image.convert("RGB").save(buffer, "JPEG", quality=quality, optimize=True)
    else:
        image.save(buffer, "PNG")
    return buffer.getvalue()


def alpha_coverage(image):
    alpha = np.asarray(image.getchannel("A"), dtype=np.uint8)
    return float((alpha > 40).mean())


def _border_background_cutout(image):
    """Fallback for clean (near-uniform) backgrounds without any model download."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    height, width = rgb.shape[:2]
    border = np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]])
    background = np.median(border, axis=0)
    distance = np.abs(rgb - background).sum(axis=2)
    mask = (distance > 48).astype(np.uint8) * 255
    mask_img = Image.fromarray(mask).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    mask_img = mask_img.filter(ImageFilter.GaussianBlur(1.2))
    result = image.copy()
    result.putalpha(mask_img)
    return result


def _rembg_cutout(image):
    from rembg import new_session, remove  # imported lazily: optional dependency
    name = "isnet-general-use"
    if name not in _SESSION:
        _SESSION[name] = new_session(name)
    output = remove(image.convert("RGB"), session=_SESSION[name], alpha_matting=False)
    return output.convert("RGBA")


def cutout(image):
    """Return (RGBA cut-out of the real product, method, ok)."""
    candidates = []
    try:
        candidates.append(("rembg-isnet", _rembg_cutout(image)))
    except Exception as exc:  # model download/runtime unavailable
        print(f"rembg cut-out unavailable ({exc}); trying border-colour cut-out.")
    candidates.append(("border-colour", _border_background_cutout(image)))
    for method, result in candidates:
        coverage = alpha_coverage(result)
        bbox = result.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        if bbox is None:
            continue
        touches = sum([bbox[0] <= 1, bbox[1] <= 1, bbox[2] >= result.width - 1, bbox[3] >= result.height - 1])
        # A usable product mask covers a sensible share of the frame and is not the whole frame.
        if 0.04 <= coverage <= 0.92 and touches < 4:
            return tight_crop(result), method, True
    return image.copy(), "original-uncut", False


def tight_crop(rgba, pad=6):
    bbox = rgba.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if not bbox:
        return rgba
    left, top, right, bottom = bbox
    left, top = max(0, left - pad), max(0, top - pad)
    right, bottom = min(rgba.width, right + pad), min(rgba.height, bottom + pad)
    return rgba.crop((left, top, right, bottom))


def dominant_colour(rgba):
    small = resize_max(rgba, 96)
    pixels = np.asarray(small, dtype=np.float32)
    mask = pixels[:, :, 3] > 128
    if not mask.any():
        return (90, 110, 140)
    rgb = pixels[:, :, :3][mask]
    # Prefer colourful pixels over near-white/near-black ones.
    saturation = rgb.max(axis=1) - rgb.min(axis=1)
    pick = rgb[saturation >= np.percentile(saturation, 60)] if len(rgb) > 20 else rgb
    return tuple(int(x) for x in pick.mean(axis=0))


def gradient_backdrop(size=CANVAS, top=(246, 247, 250), bottom=(214, 218, 226), spot=(255, 255, 255)):
    width, height = size
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
    top_arr, bottom_arr = np.array(top, np.float32), np.array(bottom, np.float32)
    base = top_arr * (1 - y) + bottom_arr * y
    base = np.repeat(base, width, axis=1)
    xs = np.linspace(-1, 1, width, dtype=np.float32)[None, :]
    ys = np.linspace(-1, 1, height, dtype=np.float32)[:, None]
    radial = np.clip(1 - (xs ** 2 * 0.9 + (ys + 0.1) ** 2 * 0.7), 0, 1)[:, :, None]
    base = base * (1 - 0.35 * radial) + np.array(spot, np.float32) * 0.35 * radial
    vignette = np.clip(1 - 0.18 * (xs ** 2 + ys ** 2), 0.8, 1)[:, :, None]
    return Image.fromarray(np.clip(base * vignette, 0, 255).astype(np.uint8), "RGB")


def tinted_backdrop(colour, size=CANVAS):
    """Studio backdrop gently tinted by the product's own colour family."""
    r, g, b = colour
    light = tuple(int(235 + (c - 128) * 0.08) for c in (r, g, b))
    dark = tuple(int(170 + (c - 128) * 0.18) for c in (r, g, b))
    return gradient_backdrop(size, top=tuple(min(255, x) for x in light), bottom=tuple(max(0, x) for x in dark))


def fit_cover(image, size=CANVAS):
    return ImageOps.fit(image.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.5))


def _shadow(width, height, strength=0.55):
    shadow = Image.new("L", (width, height), 0)
    px = shadow.load()
    cx, cy = width / 2.0, height / 2.0
    for y in range(height):
        for x in range(width):
            d = ((x - cx) / cx) ** 2 + ((y - cy) / cy) ** 2
            if d < 1:
                px[x, y] = int(255 * strength * (1 - d) ** 1.2)
    return shadow.filter(ImageFilter.GaussianBlur(max(4, width // 28)))


def composite(product_rgba, backdrop, width_frac=0.72, centre=(0.5, 0.56), reflection=True, max_height_frac=0.62):
    """Place the exact product pixels on the backdrop with a contact shadow."""
    canvas = backdrop.convert("RGB").copy()
    cw, ch = canvas.size
    pw, ph = product_rgba.size
    scale = min((cw * width_frac) / pw, (ch * max_height_frac) / ph)
    new_size = (max(1, int(pw * scale)), max(1, int(ph * scale)))
    product = product_rgba.resize(new_size, Image.LANCZOS)
    x = int(cw * centre[0] - new_size[0] / 2)
    y = int(ch * centre[1] - new_size[1] / 2)

    shadow_w, shadow_h = int(new_size[0] * 0.92), max(24, int(new_size[1] * 0.10))
    shadow = _shadow(shadow_w, shadow_h)
    sx, sy = x + (new_size[0] - shadow_w) // 2, y + new_size[1] - shadow_h // 2
    dark = Image.new("RGB", shadow.size, (20, 22, 28))
    canvas.paste(dark, (sx, sy), shadow)

    if reflection:
        mirror = ImageOps.flip(product)
        fade = Image.linear_gradient("L").resize((new_size[0], new_size[1]))
        fade = ImageOps.invert(fade).point(lambda v: int(v * 0.18))
        alpha = ImageChops.multiply(mirror.getchannel("A"), fade)
        mirror.putalpha(alpha)
        reflect_h = int(new_size[1] * 0.35)
        mirror = mirror.crop((0, 0, new_size[0], reflect_h)).filter(ImageFilter.GaussianBlur(1.5))
        canvas.paste(mirror.convert("RGB"), (x, y + new_size[1] - 2), mirror.getchannel("A"))

    canvas.paste(product.convert("RGB"), (x, y), product.getchannel("A"))
    return canvas


def save_jpeg(image, path, quality=92):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(path, "JPEG", quality=quality, optimize=True)
