def test_dependency_rollback_doc_covers_manifests_lockfiles_and_clean_installs(repo_file):
    content = repo_file("docs/dependency-security-rollback.md")

    for marker in (
        "backend/requirements.txt",
        "backend/requirements-dev.txt",
        "frontend/package.json",
        "frontend/package-lock.json",
        "npm --prefix frontend ci",
        "pip check",
        "Python 3.12",
        "Python 3.14",
        "clean environment",
    ):
        assert marker in content


def test_dependency_rollback_doc_covers_audits_images_and_schema_safety(repo_file):
    content = repo_file("docs/dependency-security-rollback.md")

    for marker in (
        "make security-pip-audit",
        "npm --prefix frontend audit --audit-level=high",
        "trivy image --severity HIGH,CRITICAL",
        "immutable image digest",
        "Gitleaks",
        "alembic downgrade",
        "make test-integration",
        "helm rollback",
        "Reintroduced Vulnerability Policy",
    ):
        assert marker in content


def test_frontend_image_install_is_lockfile_reproducible(repo_file):
    dockerfile = repo_file("frontend/Dockerfile")

    assert "COPY package*.json ./" in dockerfile
    assert "RUN npm ci" in dockerfile
    assert "RUN npm install" not in dockerfile


def test_python314_runtime_pins_use_binary_compatible_versions(repo_file):
    requirements = repo_file("backend/requirements.txt")

    assert "asyncpg==0.31.0" in requirements
    assert "psycopg2-binary==2.9.12" in requirements
    assert "pyyaml==6.0.3" in requirements


def test_npm_audit_covers_both_lockfiles_even_if_python_audit_fails(repo_file):
    import yaml

    jobs = yaml.safe_load(repo_file(".github/workflows/security.yml"))["jobs"]
    audit = jobs["npm-audit"]
    assert not audit.get("needs") and not audit["strategy"]["fail-fast"]
    assert set(audit["strategy"]["matrix"]["directory"]) == {"frontend", "desktop"}
    commands = [step.get("run", "") for step in audit["steps"]]
    assert any("audit --audit-level=high" in command and "matrix.directory" in command for command in commands)
    makefile = repo_file("Makefile")
    for directory in ("frontend", "desktop"):
        assert f"cd {directory} && npm audit --audit-level=high" in makefile


def test_unpatched_imagemath_is_excluded_from_distribution_and_unused(repo_root, repo_file):
    # GHSA-rr9w-vmjp-9cg9: remove this policy after upgrading to an upstream fix.
    for path in ("backend/Dockerfile", "backend/Dockerfile.worker"):
        dockerfile = repo_file(path)
        assert "ImageMath.py" in dockerfile and "_imagingmath*.so" in dockerfile
        assert "find_spec" in dockerfile and "'PIL.ImageMath', 'PIL._imagingmath'" in dockerfile
    gateway = repo_file("scripts/build-desktop-gateway.py")
    for module in ("PIL.ImageMath", "PIL._imagingmath"):
        assert f'"--exclude-module",\n        "{module}"' in gateway
    for folder in ("backend/app", "desktop/gateway", "atp_device_engine"):
        for path in (repo_root / folder).rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            assert "ImageMath" not in source and "_imagingmath" not in source, path
