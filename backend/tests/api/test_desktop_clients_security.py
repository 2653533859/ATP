"""Regression tests for desktop client chunked artifact upload security."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.v1.desktop_clients import _artifact_chunk_dir


def test_artifact_chunk_dir_rejects_path_traversal_upload_ids():
    for bad_id in ("..", ".", "a..b", "../escape", "sub/dir", ""):
        with pytest.raises(HTTPException) as exc:
            _artifact_chunk_dir(42, bad_id)
        assert exc.value.status_code == 400


def test_artifact_chunk_dir_accepts_safe_upload_id_inside_run_root():
    resolved = _artifact_chunk_dir(42, "trace_upload_1")
    expected_parent = (Path(tempfile.gettempdir()) / "atp_client_artifact_chunks" / "run_42").resolve()
    assert resolved.parent == expected_parent
    assert resolved.name == "trace_upload_1"
