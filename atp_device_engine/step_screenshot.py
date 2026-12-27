"""低代码主动截图必须获得可用的证据地址，附带截图为尽力采集。"""

from __future__ import annotations

from collections.abc import Callable


def screenshot_address(value: object) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def upload_step_screenshot(
    index: int,
    capture: Callable[[], bytes | None],
    uploader: Callable[[int, bytes], str | None] | None,
    *,
    required: bool,
) -> tuple[str | None, str | None]:
    if uploader is None:
        return None, "未配置截图上传服务" if required else None
    try:
        image = capture()
    except Exception:
        image = None
    if not image:
        return None, "截图采集失败，未获得图片" if required else None

    # 同一运行和步骤使用固定对象名。只重传已采集的原图，不重做设备动作。
    for _ in range(2 if required else 1):
        try:
            address = screenshot_address(uploader(index, image))
        except Exception:
            address = None
        if address:
            return address, None
    return None, "截图上传失败，未获得图片地址" if required else None
