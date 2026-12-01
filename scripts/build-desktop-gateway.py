"""Freeze the ATP-Desktop local gateway and stage platform binaries for installers."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent


def _adb_runtime_files(adb_path: Path) -> list[Path]:
    """Return adb binary plus required sibling DLLs on Windows."""
    files = [adb_path]
    if sys.platform.startswith("win"):
        for dll in ("AdbWinApi.dll", "AdbWinUsbApi.dll"):
            candidate = adb_path.parent / dll
            if candidate.is_file():
                files.append(candidate)
    return files


def stage_desktop_resources(
    *,
    repo_root: Path = REPO_ROOT,
    adb_path: Path | None = None,
    scrcpy_jar: Path | None = None,
    include_frontend_dist: bool = False,
) -> dict[str, str]:
    """Copy scrcpy-server.jar and optional adb / frontend-dist into ``desktop/resources/``."""
    res_dir = repo_root / "desktop" / "resources"
    bin_dir = res_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    staged: dict[str, str] = {}

    jar_src = scrcpy_jar or (repo_root / "backend" / "assets" / "scrcpy-server.jar")
    if jar_src.is_file():
        jar_dst = res_dir / "scrcpy-server.jar"
        shutil.copy2(jar_src, jar_dst)
        staged["scrcpy_server_jar"] = str(jar_dst)

    resolved_adb = adb_path
    if resolved_adb is None:
        exe_name = "adb.exe" if sys.platform.startswith("win") else "adb"
        which_adb = shutil.which(exe_name)
        if which_adb:
            resolved_adb = Path(which_adb)
    if resolved_adb is not None and resolved_adb.is_file():
        for src in _adb_runtime_files(resolved_adb):
            dst = bin_dir / src.name
            shutil.copy2(src, dst)
            staged[f"bin/{src.name}"] = str(dst)

    if include_frontend_dist:
        fe_src = repo_root / "frontend" / "dist"
        fe_dst = res_dir / "frontend-dist"
        if fe_src.is_dir():
            if fe_dst.exists():
                shutil.rmtree(fe_dst)
            shutil.copytree(fe_src, fe_dst)
            staged["frontend_dist"] = str(fe_dst)

    return staged


def build_gateway_binary(
    *,
    repo_root: Path = REPO_ROOT,
    python_bin: str | None = None,
    stage_resources_only: bool = False,
    include_frontend_dist: bool = False,
    adb_path: Path | None = None,
) -> Path:
    """Build ``desktop/resources/gateway-bin/atp-desktop-gateway`` using PyInstaller."""
    gateway_dir = repo_root / "desktop" / "resources" / "gateway-bin"
    stage_desktop_resources(
        repo_root=repo_root,
        adb_path=adb_path,
        include_frontend_dist=include_frontend_dist,
    )
    if stage_resources_only:
        gateway_dir.mkdir(parents=True, exist_ok=True)
        return gateway_dir

    py = python_bin or sys.executable
    build_root = repo_root / ".local-run" / "desktop-pyinstaller"
    dist_path = build_root / "dist"
    work_path = build_root / "work"
    spec_path = build_root / "spec"
    build_root.mkdir(parents=True, exist_ok=True)

    entry = repo_root / "desktop" / "gateway" / "__main__.py"
    cmd = [
        py,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--console",
        "--noupx",
        "--name",
        "atp-desktop-gateway",
        "--distpath",
        str(dist_path),
        "--workpath",
        str(work_path),
        "--specpath",
        str(spec_path),
        "--paths",
        str(repo_root),
        "--collect-submodules",
        "desktop.gateway",
        "--collect-submodules",
        "atp_device_engine",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "fastapi",
        "--collect-submodules",
        "starlette",
        "--collect-submodules",
        "websockets",
        "--collect-submodules",
        "httpx",
        "--collect-submodules",
        "pydantic",
        "--collect-submodules",
        "PIL",
        "--collect-data",
        "PIL",
        "--hidden-import",
        "PIL.Image",
        str(entry),
    ]
    subprocess.run(cmd, check=True, cwd=str(repo_root))

    built_dir = dist_path / "atp-desktop-gateway"
    if not built_dir.is_dir():
        raise FileNotFoundError(f"PyInstaller output directory missing: {built_dir}")

    if gateway_dir.exists():
        for child in gateway_dir.iterdir():
            if child.name == ".gitkeep":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    gateway_dir.mkdir(parents=True, exist_ok=True)
    for item in built_dir.iterdir():
        dst = gateway_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)
    return gateway_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build frozen ATP-Desktop gateway & stage tools.")
    parser.add_argument("--python", default=None, help="Python executable containing PyInstaller")
    parser.add_argument("--adb-path", default=None, help="Optional explicit path to adb executable")
    parser.add_argument("--stage-only", action="store_true", help="Only stage adb/scrcpy-server without PyInstaller")
    parser.add_argument("--include-frontend-dist", action="store_true", help="Bundle frontend/dist fallback copy")
    args = parser.parse_args(argv)

    out = build_gateway_binary(
        python_bin=args.python,
        stage_resources_only=bool(args.stage_only),
        include_frontend_dist=bool(args.include_frontend_dist),
        adb_path=Path(args.adb_path) if args.adb_path else None,
    )
    print(f"Staged ATP-Desktop resources in: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
