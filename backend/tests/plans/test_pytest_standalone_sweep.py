"""Keep concurrent standalone pytest runs isolated on Windows."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[3]


def test_each_standalone_file_receives_a_unique_basetemp(monkeypatch):
    path = ROOT / "scripts" / "pytest-standalone-sweep.py"
    spec = importlib.util.spec_from_file_location("pytest_standalone_sweep", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    first = ROOT / "backend" / "tests" / "worker" / "test_celery_routing.py"
    second = ROOT / "backend" / "tests" / "worker" / "test_tasks_performance.py"

    assert module.run_one(first, timeout=5)[1] == 0
    assert module.run_one(second, timeout=5)[1] == 0
    assert module.run_one(first, timeout=5)[1] == 0
    basetemps = [Path(command[command.index("--basetemp") + 1]) for command in calls]
    assert len(set(basetemps)) == 3
    assert all(not path.exists() for path in basetemps)
    assert all(path.parent == Path(tempfile.gettempdir()) / "atp-pytest-standalone" for path in basetemps)
