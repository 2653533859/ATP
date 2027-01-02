from tests._paths import read_locale_bundle, repo_path


def test_run_detail_gates_create_bug_action_by_role():
    content = repo_path("frontend/src/views/run/RunDetail.vue").read_text(encoding="utf-8")

    assert "useAuthStore" in content
    assert "const canCreateBug = computed(" in content
    assert "v-if=\"canCreateBug && run && (run.status === 'failed' || run.status === 'error')\"" in content


def test_run_detail_has_investigation_workspace():
    content = repo_path("frontend/src/views/run/RunDetail.vue").read_text(encoding="utf-8")
    zh = read_locale_bundle("zh-CN")
    en = read_locale_bundle("en-US")

    assert "investigation-panel" in content
    assert "failedOrErrorSteps" in content
    assert "screenshotCount" in content
    assert "primaryErrorSummary" in content
    assert "diagnosisStatusText" in content
    assert "focusStep(step.step_index)" in content
    assert "data-run-step" in content
    assert "排查工作台" in zh
    assert "Investigation workspace" in en
