# scripts/archive

这里存放已完成验收的一次性脚本和已退役的安装工具，保留历史操作记录供复查。

- 不在 `make lint` / `make format-check`、CI ruff 步骤和 pre-commit 钩子的受检范围内
  （受检范围统一由根目录 `pyproject.toml` 配置），也不被任何测试、Makefile 目标或其它脚本调用。
- 不保证随主线代码演进继续可运行；需要重新验收时请以当前代码为准重写，而不是直接复用。
- Python 脚本可在仓库根目录执行 `python scripts/archive/<脚本名>`。旧版浏览器安装脚本依赖当年的 Windows 单机安装目录，当前录制环境见 [Web 录制手册](../../docs/web-recording-worker.md)。

| 脚本 | 对应证据文档 |
| --- | --- |
| `install-windows-browsers.ps1` | 旧版 Windows 单机包的本地 Playwright 驱动，见[退役说明](../../docs/legacy-tunnel-decommission.md) |
| `android-agent-model-probe.py` | `docs/evidence/android-agent-m0-qishui-model-20261106.md` |
| `android_agent_m2_live_setup.py`、`android_agent_m2_probe_model.py`、`android_agent_m2_keycheck.py`、`android_agent_m2_action_matrix.py`、`android_agent_m2_live_e2e.py`、`android_agent_m2_live_safety.py` | `docs/evidence/android-agent-m2-real-device-20261111.md` |
| `android_agent_m3_smoke.py` | `docs/evidence/android-agent-m3-draft-replay-20261111.md` |
| `verify_d0_physical_data_dir.py` | `docs/evidence/d5-node-grant-field-acceptance-2026-11-03.md` |
