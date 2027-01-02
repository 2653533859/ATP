"""Hermes project retrieval API package.

import 顺序设计：先把所有可被 monkeypatch 的外部依赖与 logger 挂到包命名空间，
再 import 子模块；子模块通过 ``import app.api.v1.hermes as _hermes`` 引用它们，
确保原有 ``monkeypatch.setattr(hermes, "X", fake)`` 100% 兼容。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.api.deps import assert_project_access, get_current_user
from app.core.encryption import decrypt
from app.models.bootstrap import load_all_models
from app.services.ai_case.llm_client import call_llm
from app.services.ai_governance import check_and_incr_daily_limit
from app.services.audit import write_audit_log
from app.schemas.hermes import HermesFeedbackIn
from app.services.hermes import (
    HERMES_EVALUATION_SET_ID,
    HERMES_EVALUATION_SET_VERSION,
    hermes_evaluation_case,
)
from app.services.hermes_orchestration import plan_read_tools
from app.services.hermes_tools import execute_read_tool

logger = logging.getLogger("app.api.v1.hermes")

load_all_models()

from .common import (  # noqa: E402
    _case_candidates,
    _commit_hermes_state,
    _enum_value,
    _get_or_create_session,
    _knowledge_candidates,
    _owned_session,
    _record_evaluation_metrics,
    _record_planner_metrics,
    _requirement_candidates,
    _safe_increment,
    _safe_metric_float,
    _updated_bounds,
)
from . import drafts, orchestration, query, sessions  # noqa: E402
from .orchestration import (  # noqa: E402
    _try_model_tool_plan,
    execute_hermes_tool,
    list_hermes_tools,
    orchestrate_hermes,
)
from .query import _chat_llm_answer, _llm_answer, query_hermes  # noqa: E402
from .sessions import (  # noqa: E402
    create_hermes_session,
    delete_hermes_session,
    hermes_evaluation_set,
    hermes_governance_summary,
    list_hermes_sessions,
    submit_hermes_feedback,
    update_hermes_session,
)
from .drafts import (  # noqa: E402
    _check_draft_revision,
    _parse_positive_int_id,
    _selected_suite_ids,
    _validated_action_payload,
    _validated_draft_suite_items,
    confirm_hermes_draft,
    create_hermes_draft,
    delete_hermes_draft,
    update_hermes_draft,
)

router = APIRouter(tags=["智能中枢"])
for _sub in (orchestration, query, sessions, drafts):
    router.routes.extend(_sub.router.routes)

__all__ = [
    "router",
    "logger",
    "assert_project_access",
    "get_current_user",
    "decrypt",
    "call_llm",
    "check_and_incr_daily_limit",
    "write_audit_log",
    "hermes_evaluation_case",
    "HERMES_EVALUATION_SET_ID",
    "HERMES_EVALUATION_SET_VERSION",
    "HermesFeedbackIn",
    "plan_read_tools",
    "execute_read_tool",
    "_case_candidates",
    "_commit_hermes_state",
    "_enum_value",
    "_get_or_create_session",
    "_knowledge_candidates",
    "_owned_session",
    "_record_evaluation_metrics",
    "_record_planner_metrics",
    "_requirement_candidates",
    "_safe_increment",
    "_safe_metric_float",
    "_updated_bounds",
    "_try_model_tool_plan",
    "execute_hermes_tool",
    "list_hermes_tools",
    "orchestrate_hermes",
    "_chat_llm_answer",
    "_llm_answer",
    "query_hermes",
    "create_hermes_session",
    "delete_hermes_session",
    "hermes_evaluation_set",
    "hermes_governance_summary",
    "list_hermes_sessions",
    "submit_hermes_feedback",
    "update_hermes_session",
    "_check_draft_revision",
    "_parse_positive_int_id",
    "_selected_suite_ids",
    "_validated_action_payload",
    "_validated_draft_suite_items",
    "confirm_hermes_draft",
    "create_hermes_draft",
    "delete_hermes_draft",
    "update_hermes_draft",
    "orchestration",
    "query",
    "sessions",
    "drafts",
]
