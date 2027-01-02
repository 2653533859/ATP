"""桌面和 Worker 共用的低代码步骤插值薄封装，实现统一收敛于 atp_device_engine。"""

from __future__ import annotations

from atp_device_engine.step_variables import render_step_params, render_step_text

__all__ = ["render_step_params", "render_step_text"]
