"""Region-based OCR extraction helpers for Android visual steps."""

from __future__ import annotations

import io
import re
import threading
from typing import Any

from PIL import Image, UnidentifiedImageError

_MAX_REGEX_LEN = 200
_RAPIDOCR_LOCK = threading.Lock()
_RAPIDOCR_ENGINE: Any = None


def _has_nested_quantifier(pattern: str) -> bool:
    """Linear-time check rejecting quantified groups containing inner quantifiers or alternations."""
    stack: list[bool] = []
    i = 0
    n = len(pattern)
    in_char_class = False
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if in_char_class:
            if ch == "]":
                in_char_class = False
            i += 1
            continue
        if ch == "[":
            in_char_class = True
            i += 1
            continue
        if ch == "(":
            stack.append(False)
            i += 1
            continue
        if ch == ")":
            group_risky = stack.pop() if stack else False
            j = i + 1
            if j < n and pattern[j] in ("+", "*", "{"):
                if group_risky:
                    return True
                if stack:
                    stack[-1] = True
            elif group_risky and stack:
                stack[-1] = True
            i += 1
            continue
        if ch in ("+", "*", "{", "|") and stack:
            stack[-1] = True
        i += 1
    return False


def _get_rapidocr_engine() -> Any:
    global _RAPIDOCR_ENGINE
    if _RAPIDOCR_ENGINE is not None:
        return _RAPIDOCR_ENGINE
    with _RAPIDOCR_LOCK:
        if _RAPIDOCR_ENGINE is None:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

            _RAPIDOCR_ENGINE = RapidOCR()
    return _RAPIDOCR_ENGINE


def parse_normalized_region(raw_region: Any) -> tuple[float, float, float, float] | None:
    """Parse normalized [x1, y1, x2, y2] in 0..1 from list/tuple/string."""
    coords: list[float] | None = None
    if isinstance(raw_region, (list, tuple)) and len(raw_region) == 4:
        try:
            coords = [float(item) for item in raw_region]
        except (TypeError, ValueError):
            return None
    elif isinstance(raw_region, str):
        cleaned = raw_region.strip()
        if cleaned.startswith("[") and cleaned.endswith("]"):
            cleaned = cleaned[1:-1]
        parts = [part.strip() for part in cleaned.split(",") if part.strip()]
        if len(parts) == 4:
            try:
                coords = [float(part) for part in parts]
            except ValueError:
                return None
    if not coords:
        return None
    x1, y1, x2, y2 = coords
    if not all(0.0 <= val <= 1.0 for val in coords):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def crop_screenshot_region(screenshot_bytes: bytes, region: tuple[float, float, float, float]) -> bytes:
    """Crop normalized region from a PNG/JPEG screenshot and return PNG bytes."""
    try:
        with Image.open(io.BytesIO(screenshot_bytes)) as opened:
            image = opened.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"OCR 截图图像无法解码: {exc}") from exc
    try:
        width, height = image.size
        rx1 = max(0, min(width - 1, int(round(region[0] * width))))
        ry1 = max(0, min(height - 1, int(round(region[1] * height))))
        rx2 = max(rx1 + 1, min(width, int(round(region[2] * width))))
        ry2 = max(ry1 + 1, min(height, int(round(region[3] * height))))
        cropped = image.crop((rx1, ry1, rx2, ry2))
        try:
            buf = io.BytesIO()
            cropped.save(buf, format="PNG")
            return buf.getvalue()
        finally:
            cropped.close()
    finally:
        image.close()


def apply_ocr_extract_rule(raw_text: str, extract_rule: Any, *, pattern: Any = None) -> str:
    """Normalize extracted text according to rule preset/regex."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    if isinstance(extract_rule, dict):
        rule_type = str(extract_rule.get("extract_rule") or "preset").strip().lower()
        pat = str(extract_rule.get("pattern") or pattern or "").strip()
    else:
        rule_type = str(extract_rule or "preset").strip().lower()
        pat = str(pattern or "").strip()
    if pat:
        if len(pat) > _MAX_REGEX_LEN or _has_nested_quantifier(pat):
            raise ValueError("OCR 提取正则表达式过长或存在回溯风险")
        try:
            compiled = re.compile(pat)
        except re.error as exc:
            raise ValueError(f"OCR 提取正则表达式无效: {exc}") from exc
        matched = compiled.search(text)
        if matched:
            if matched.groups():
                captured = next((g for g in matched.groups() if g is not None), matched.group(0))
            else:
                captured = matched.group(0)
            return captured.strip()
        return ""
    if rule_type in {"digits", "number"}:
        matched = re.search(r"-?\d+(?:\.\d+)?", text)
        return matched.group(0) if matched else ""
    return " ".join(text.split())


def recognize_image_text(image_bytes: bytes) -> tuple[str | None, str | None]:
    """Recognize text using available local OCR backend (rapidocr or pytesseract)."""
    try:
        engine = _get_rapidocr_engine()
        result, _ = engine(image_bytes)
        lines = [str(item[1]).strip() for item in (result or []) if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines), None
    except ImportError:
        pass
    except Exception as exc:
        return None, f"RapidOCR 识别失败: {exc}"

    try:
        import pytesseract  # type: ignore[import-untyped]

        with Image.open(io.BytesIO(image_bytes)) as image:
            text = str(pytesseract.image_to_string(image, lang="chi_sim+eng") or "").strip()
        return text, None
    except ImportError:
        return None, "OCR 引擎未安装（缺少 rapidocr_onnxruntime 或 pytesseract + tesseract）"
    except Exception as exc:
        return None, f"Tesseract 识别失败: {exc}"
