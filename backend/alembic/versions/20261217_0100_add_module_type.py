"""Add module_type domain isolation to modules and backfill existing module trees."""

from __future__ import annotations

from collections import defaultdict

from alembic import op
import sqlalchemy as sa

revision: str = "20261217_0100"
down_revision: str | None = "20261212_0099"
branch_labels: str | None = None
depends_on: str | None = None

_INDEX_NAME = "ix_modules_project_id_module_type"


def _case_type_to_domain(raw_case_type: str | None) -> str | None:
    ct = (raw_case_type or "").strip().lower()
    if ct == "web":
        return "web"
    if ct in {"android", "ios"}:
        return "app"
    if ct in {"api", "graphql", "grpc", "websocket"}:
        return "api"
    return None


def _compute_backfill_updates(
    modules: list[tuple[int, int | None, str]],
    case_domains_by_module: dict[int, set[str]],
) -> tuple[dict[int, str], set[int]]:
    """Compute homogeneous domain assignment per module tree and unlink conflicting cross-domain children."""
    by_id = {mid: (parent_id, mtype or "general") for mid, parent_id, mtype in modules}
    children_map: dict[int, list[int]] = defaultdict(list)
    for mid, parent_id, _ in modules:
        if parent_id is not None and parent_id in by_id and parent_id != mid:
            children_map[parent_id].append(mid)

    def _find_root(mid: int) -> int:
        visited = {mid}
        curr = mid
        while True:
            parent_id = by_id[curr][0]
            if parent_id is None or parent_id not in by_id or parent_id in visited:
                return curr
            visited.add(parent_id)
            curr = parent_id

    def _collect_subtree(root_id: int) -> list[int]:
        seen = {root_id}
        order = [root_id]
        stack = [root_id]
        while stack:
            node_id = stack.pop()
            for child_id in children_map.get(node_id, []):
                if child_id not in seen:
                    seen.add(child_id)
                    order.append(child_id)
                    stack.append(child_id)
        return order

    # 1. Determine each node's own direct domain when still 'general'
    direct_domain: dict[int, str] = {}
    for mid, (_, existing_type) in by_id.items():
        if existing_type != "general":
            direct_domain[mid] = existing_type
            continue
        domains = case_domains_by_module.get(mid, set())
        direct_domain[mid] = next(iter(domains)) if len(domains) == 1 else "general"

    # 2. Propagate uniform domain across connected trees when possible; unlink mixed-domain children
    target_type: dict[int, str] = dict(direct_domain)
    unlink_parent: set[int] = set()
    processed_roots: set[int] = set()

    for mid in by_id:
        root_id = _find_root(mid)
        if root_id in processed_roots:
            continue
        processed_roots.add(root_id)
        subtree_ids = _collect_subtree(root_id)

        all_case_domains: set[str] = set()
        non_general_types: set[str] = set()
        for nid in subtree_ids:
            all_case_domains.update(case_domains_by_module.get(nid, set()))
            if by_id[nid][1] != "general":
                non_general_types.add(by_id[nid][1])

        effective_domains = non_general_types | all_case_domains
        if len(effective_domains) == 1:
            sole_domain = next(iter(effective_domains))
            for nid in subtree_ids:
                if by_id[nid][1] == "general":
                    target_type[nid] = sole_domain
        else:
            # Mixed domains in one tree: unlink any child whose resolved domain differs from its parent
            for nid in subtree_ids:
                parent_id = by_id[nid][0]
                if parent_id is not None and parent_id in target_type and target_type[nid] != target_type[parent_id]:
                    unlink_parent.add(nid)

    updates = {mid: new_type for mid, new_type in target_type.items() if new_type != by_id[mid][1]}
    return updates, unlink_parent


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())
    if "modules" not in table_names:
        return

    existing_cols = {col["name"] for col in inspector.get_columns("modules")}
    if "module_type" not in existing_cols:
        op.add_column(
            "modules",
            sa.Column("module_type", sa.String(16), nullable=False, server_default="general"),
        )

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("modules")}
    if _INDEX_NAME not in existing_indexes:
        op.create_index(_INDEX_NAME, "modules", ["project_id", "module_type"], unique=False)

    if "test_cases" not in table_names:
        return

    mod_rows = bind.execute(sa.text("SELECT id, parent_id, module_type FROM modules")).all()
    if not mod_rows or not any((row[2] or "general") == "general" for row in mod_rows):
        return

    case_rows = bind.execute(
        sa.text(
            "SELECT module_id, LOWER(CAST(case_type AS TEXT)) AS ctype "
            "FROM test_cases "
            "GROUP BY module_id, LOWER(CAST(case_type AS TEXT))"
        )
    ).all()
    case_domains_by_module: dict[int, set[str]] = defaultdict(set)
    for mod_id, raw_ctype in case_rows:
        if mod_id is None:
            continue
        domain = _case_type_to_domain(raw_ctype)
        if domain is not None:
            case_domains_by_module[int(mod_id)].add(domain)

    modules_list = [(int(r[0]), int(r[1]) if r[1] is not None else None, str(r[2] or "general")) for r in mod_rows]
    updates, unlink_parent = _compute_backfill_updates(modules_list, case_domains_by_module)

    if updates:
        grouped_ids: dict[str, list[int]] = defaultdict(list)
        for mid, new_type in updates.items():
            grouped_ids[new_type].append(mid)
        for new_type, ids in grouped_ids.items():
            stmt = sa.text("UPDATE modules SET module_type = :mtype WHERE id IN :ids").bindparams(
                sa.bindparam("mtype", value=new_type),
                sa.bindparam("ids", value=ids, expanding=True),
            )
            op.execute(stmt)

    if unlink_parent:
        stmt = sa.text("UPDATE modules SET parent_id = NULL WHERE id IN :ids").bindparams(
            sa.bindparam("ids", value=sorted(unlink_parent), expanding=True)
        )
        op.execute(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "modules" not in set(inspector.get_table_names()):
        return

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("modules")}
    if _INDEX_NAME in existing_indexes:
        op.drop_index(_INDEX_NAME, table_name="modules")

    existing_cols = {col["name"] for col in inspector.get_columns("modules")}
    if "module_type" in existing_cols:
        op.drop_column("modules", "module_type")
