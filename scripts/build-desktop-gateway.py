"""Freeze the ATP-Desktop local gateway and stage platform binaries for installers."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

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


def _expected_chromium_executable(python_bin: str) -> Path:
    """Ask the interpreter used to freeze the gateway for its platform-specific Chromium path."""
    probe = (
        "from playwright.sync_api import sync_playwright\n"
        "with sync_playwright() as pw:\n"
        "    print(pw.chromium.executable_path)"
    )
    result = subprocess.run(
        [python_bin, "-X", "utf8", "-c", probe], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return Path(result.stdout.strip())


def _find_chromium_dir(python_bin: str, explicit_path: Path | None) -> Path:
    expected = _expected_chromium_executable(python_bin)
    revision = next((parent for parent in expected.parents if parent.name.startswith("chromium-")), None)
    if revision is None:
        raise ValueError(f"Unrecognized Playwright Chromium executable path: {expected}")
    source = revision
    if explicit_path is not None:
        source = explicit_path if explicit_path.name == revision.name else explicit_path / revision.name
    executable = source / expected.relative_to(revision)
    if not executable.is_file():
        raise FileNotFoundError(
            f"Missing Playwright Chromium executable: {executable}. "
            "Run `python -m playwright install chromium --no-shell` before packaging."
        )
    return source


def stage_desktop_resources(
    *,
    repo_root: Path = REPO_ROOT,
    adb_path: Path | None = None,
    scrcpy_jar: Path | None = None,
    python_bin: str | None = None,
    include_frontend_dist: bool = False,
    include_playwright_browsers: bool = False,
    playwright_browsers_path: Path | None = None,
) -> dict[str, str]:
    """Copy scrcpy-server.jar and optional adb / frontend-dist / Playwright Chromium into ``desktop/resources/``."""
    chromium_src = None
    if include_playwright_browsers:
        chromium_src = _find_chromium_dir(python_bin or sys.executable, playwright_browsers_path)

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

    if chromium_src is not None:
        pw_root = res_dir / "playwright-browsers"
        pw_root.mkdir(parents=True, exist_ok=True)
        chromium_dst = pw_root / chromium_src.name
        if chromium_src.resolve() != chromium_dst.resolve():
            # Copy completely before replacing the last successful build's browser.
            with TemporaryDirectory(dir=res_dir) as tmp:
                staged_dir = Path(tmp) / chromium_src.name
                shutil.copytree(chromium_src, staged_dir, symlinks=sys.platform == "darwin")
                if chromium_dst.exists():
                    shutil.rmtree(chromium_dst)
                staged_dir.rename(chromium_dst)
        for old_dir in pw_root.glob("chromium-*"):
            if old_dir.is_dir() and old_dir != chromium_dst:
                shutil.rmtree(old_dir)
        staged["playwright_chromium"] = str(chromium_dst)

    return staged


def build_gateway_binary(
    *,
    repo_root: Path = REPO_ROOT,
    python_bin: str | None = None,
    stage_resources_only: bool = False,
    include_frontend_dist: bool = False,
    include_playwright_browsers: bool = False,
    playwright_browsers_path: Path | None = None,
    adb_path: Path | None = None,
) -> Path:
    """Build ``desktop/resources/gateway-bin/atp-desktop-gateway`` using PyInstaller."""
    gateway_dir = repo_root / "desktop" / "resources" / "gateway-bin"
    stage_desktop_resources(
        repo_root=repo_root,
        python_bin=python_bin,
        adb_path=adb_path,
        include_frontend_dist=include_frontend_dist,
        include_playwright_browsers=include_playwright_browsers,
        playwright_browsers_path=playwright_browsers_path,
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
        "--collect-all",
        "uiautomator2",
        "--copy-metadata",
        "uiautomator2",
        "--collect-submodules",
        "desktop.gateway",
        "--collect-submodules",
        "atp_device_engine",
        "--collect-data",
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
        # GHSA-rr9w-vmjp-9cg9: omit unused ImageMath and its native extension.
        "--exclude-module",
        "PIL.ImageMath",
        "--exclude-module",
        "PIL._imagingmath",
        "--collect-data",
        "PIL",
        "--hidden-import",
        "PIL.Image",
        "--collect-submodules",
        "playwright",
        "--collect-data",
        "playwright",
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
    parser.add_argument(
        "--include-playwright-browsers",
        action="store_true",
        help="Bundle Playwright Chromium browser directory into desktop/resources/playwright-browsers",
    )
    parser.add_argument(
        "--playwright-browsers-path",
        default=None,
        help="Playwright cache root or matching chromium-<revision> directory",
    )
    args = parser.parse_args(argv)

    out = build_gateway_binary(
        python_bin=args.python,
        stage_resources_only=bool(args.stage_only),
        include_frontend_dist=bool(args.include_frontend_dist),
        include_playwright_browsers=bool(args.include_playwright_browsers),
        playwright_browsers_path=Path(args.playwright_browsers_path) if args.playwright_browsers_path else None,
        adb_path=Path(args.adb_path) if args.adb_path else None,
    )
    print(f"Staged ATP-Desktop resources in: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
