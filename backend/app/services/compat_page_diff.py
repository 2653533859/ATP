"""Pure-Pillow visual compatibility screenshot comparison & overlay generator."""

from __future__ import annotations

import io
from typing import Any

from PIL import Image, ImageChops, UnidentifiedImageError

MAX_SCREENSHOT_PIXELS = 40_000_000


def _open_bounded_rgba(raw_bytes: bytes) -> Image.Image:
    prev_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_SCREENSHOT_PIXELS
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            if opened.width <= 0 or opened.height <= 0 or opened.width * opened.height > MAX_SCREENSHOT_PIXELS:
                raise ValueError("截图分辨率超出允许上限")
            return opened.convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError(f"无效或损坏的截图图像: {exc}") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_limit


def get_image_resolution(image_bytes: bytes) -> str | None:
    """Inspect image dimensions safely without loading or decoding full pixel raster."""
    prev_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_SCREENSHOT_PIXELS
    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            width, height = opened.width, opened.height
            if width <= 0 or height <= 0 or width * height > MAX_SCREENSHOT_PIXELS:
                return None
            return f"{width}x{height}"
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        return None
    finally:
        Image.MAX_IMAGE_PIXELS = prev_limit


def _fit_candidate_to_baseline(
    cand_img: Image.Image, target_size: tuple[int, int]
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Scale candidate preserving aspect ratio onto a neutral RGBA canvas and return active bounds."""
    base_w, base_h = target_size
    if cand_img.size == target_size:
        return cand_img, (0, 0, base_w, base_h)
    scale = min(base_w / max(1, cand_img.width), base_h / max(1, cand_img.height))
    fit_w = max(1, int(round(cand_img.width * scale)))
    fit_h = max(1, int(round(cand_img.height * scale)))
    resized = cand_img.resize((fit_w, fit_h), Image.Resampling.BILINEAR)
    canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
    offset_x = max(0, (base_w - fit_w) // 2)
    offset_y = max(0, (base_h - fit_h) // 2)
    canvas.paste(resized, (offset_x, offset_y))
    resized.close()
    return canvas, (offset_x, offset_y, offset_x + fit_w, offset_y + fit_h)


def compare_page_screenshots(
    baseline_bytes: bytes,
    candidate_bytes: bytes,
    *,
    pixel_threshold: int = 24,
    warning_pct: float = 2.0,
    fail_pct: float = 10.0,
) -> dict[str, Any]:
    """Compare candidate screenshot against baseline using Pillow without OpenCV dependency."""
    base_img = _open_bounded_rgba(baseline_bytes)
    cand_img = _open_bounded_rgba(candidate_bytes)
    try:
        same_resolution = base_img.size == cand_img.size
        base_res = f"{base_img.width}x{base_img.height}"
        cand_res = f"{cand_img.width}x{cand_img.height}"
        compare_cand, active_box = _fit_candidate_to_baseline(cand_img, base_img.size)
        base_crop: Image.Image | None = None
        cand_crop: Image.Image | None = None
        base_bg: Image.Image | None = None
        cand_bg: Image.Image | None = None
        diff: Image.Image | None = None
        r: Image.Image | None = None
        g: Image.Image | None = None
        b: Image.Image | None = None
        max_channel_diff: Image.Image | None = None
        active_mask: Image.Image | None = None
        full_mask: Image.Image | None = None
        cand_rgb: Image.Image | None = None
        highlight_tint: Image.Image | None = None
        blended_highlight: Image.Image | None = None
        overlay_img: Image.Image | None = None
        try:
            x0, y0, x1, y1 = active_box
            base_crop = base_img.crop(active_box)
            cand_crop = compare_cand.crop(active_box)
            base_bg = Image.new("RGB", base_crop.size, (255, 255, 255))
            cand_bg = Image.new("RGB", cand_crop.size, (255, 255, 255))
            base_bg.paste(base_crop, mask=base_crop.getchannel("A"))
            cand_bg.paste(cand_crop, mask=cand_crop.getchannel("A"))
            diff = ImageChops.difference(base_bg, cand_bg)
            r, g, b = diff.split()
            max_channel_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)
            active_mask = max_channel_diff.point(lambda val: 255 if val > pixel_threshold else 0)
            total_pixels = max(1, (x1 - x0) * (y1 - y0))
            changed_count = int(active_mask.histogram()[255])

            diff_ratio = round((changed_count / total_pixels) * 100.0, 2)
            if diff_ratio > fail_pct:
                status = "FAIL"
            elif diff_ratio > warning_pct:
                status = "WARNING"
            else:
                status = "PASS"

            full_mask = Image.new("L", base_img.size, 0)
            full_mask.paste(active_mask, (x0, y0))
            cand_rgb = Image.new("RGB", compare_cand.size, (20, 20, 24))
            cand_rgb.paste(compare_cand, mask=compare_cand.getchannel("A"))
            highlight_tint = Image.new("RGB", cand_rgb.size, (220, 40, 90))
            blended_highlight = Image.blend(cand_rgb, highlight_tint, 0.55)
            overlay_img = Image.composite(blended_highlight, cand_rgb, full_mask)
            buf = io.BytesIO()
            overlay_img.save(buf, format="PNG")
            return {
                "status": status,
                "diff_ratio": diff_ratio,
                "same_resolution": same_resolution,
                "baseline_resolution": base_res,
                "candidate_resolution": cand_res,
                "diff_overlay_png": buf.getvalue(),
            }
        finally:
            for im in (
                overlay_img,
                blended_highlight,
                highlight_tint,
                cand_rgb,
                full_mask,
                active_mask,
                max_channel_diff,
                b,
                g,
                r,
                diff,
                cand_bg,
                base_bg,
                cand_crop,
                base_crop,
            ):
                if im is not None:
                    im.close()
            if compare_cand is not cand_img:
                compare_cand.close()
    finally:
        base_img.close()
        cand_img.close()
