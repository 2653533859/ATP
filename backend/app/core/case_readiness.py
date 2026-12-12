"""用例展示、请求和实际执行共用的资格规则。"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.case import TestCase


def execution_block_reason(case: "TestCase | None") -> str | None:
    if case is None:
        return "用例不存在"
    if case.status != "active":
        return "仅 active 状态用例可执行"
    if case.review_status != "approved":
        return "仅审核通过的用例可执行"
    if case.automation_status not in {"auto", "semi_auto"}:
        return "当前用例未配置为可自动执行"
    return None
