"""依赖卫生契约（Q13-06）：allowScripts 白名单与文档一致，覆盖所有已知
带 install script 的传递依赖，防止未审脚本悄悄溜入。"""

import json

from packaging.version import Version


def test_allow_scripts_covers_known_install_script_packages(repo_root):
    package_json = json.loads((repo_root / "frontend" / "package.json").read_text(encoding="utf-8"))
    allow_scripts = package_json.get("allowScripts", {})

    # 这三个是当前依赖树中带 install/postinstall 脚本的传递依赖，
    # 各自用途与安全评估见 docs/dependency-hygiene.md。
    for pkg in ("core-js", "fsevents", "vue-demi"):
        assert allow_scripts.get(pkg) is True, f"{pkg} 缺少 allowScripts 审批"


def test_dependency_hygiene_doc_records_each_allowlisted_package(repo_file):
    content = repo_file("docs/dependency-hygiene.md")
    for marker in ("fsevents", "core-js", "vue-demi", "npm ci", "0 vulnerabilities", "Refresh Policy"):
        assert marker in content


def test_frontend_overrides_pin_supported_versions(repo_root):
    package_json = json.loads((repo_root / "frontend" / "package.json").read_text(encoding="utf-8"))
    overrides = package_json.get("overrides", {})

    # glob 9 至 14.0.5 仍受影响。检查声明下限和实际安装版本，避免旧锁文件回退。
    assert Version(overrides["glob"].removeprefix("^")) >= Version("14.0.6")
    assert package_json["dependencies"]["vue-i18n"].startswith("^11")


def test_frontend_lockfile_resolves_patched_dependencies(repo_root):
    packages = json.loads((repo_root / "frontend" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    for name, minimum in {
        "glob": "14.0.6",
        "vue-i18n": "11.4.22",
        "@intlify/core-base": "11.4.22",
        "@intlify/shared": "11.4.22",
        "axios": "1.22.0",
        "dompurify": "3.5.0",
        "vite": "8.3.7",
    }.items():
        versions = [Version(pkg["version"]) for path, pkg in packages.items() if path.endswith(f"node_modules/{name}")]
        assert versions and min(versions) >= Version(minimum), (name, versions)


def test_desktop_packaging_uses_patched_tools_and_disables_unused_squirrel_script(repo_root):
    root = repo_root / "desktop"
    manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
    packages = json.loads((root / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    assert manifest["allowScripts"]["electron-winstaller"] is False
    assert Version(packages["node_modules/electron"]["version"]) >= Version("43.0.0")
    assert Version(packages["node_modules/electron-builder"]["version"]) >= Version("26.14.0")
    for path, package in packages.items():
        if path.endswith("node_modules/tar"):
            assert Version(package["version"]) >= Version("8.0.2")
