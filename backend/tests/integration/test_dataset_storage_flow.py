"""真实 PostgreSQL 版本冲突回滚时，MinIO 必须保留已提交的当前对象和版本。"""

import pytest
from fastapi import HTTPException
from sqlalchemy import select


@pytest.mark.integration
@pytest.mark.asyncio
async def test_dataset_conflict_removes_only_the_losing_uploads(async_client, auth_headers, db_session, unique_name):
    from app.api.v1.datasets import _dataset_write, _snapshot_dataset, _store_current_rows
    from app.core.minio_client import list_objects
    from app.models.dataset import TestDataset, TestDatasetVersion
    from app.services.dataset_storage import rows_from_source

    project = await async_client.post(
        "/api/v1/projects",
        headers=auth_headers,
        json={"name": unique_name, "project_code": f"IT-DS-{unique_name}"},
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    original = [{"value": "original"}]
    committed = [{"value": "committed"}]
    rejected = [{"value": "rejected"}]
    created = await async_client.post(
        "/api/v1/datasets",
        headers=auth_headers,
        json={"name": unique_name, "project_id": project_id, "storage_mode": "minio", "rows": original},
    )
    assert created.status_code == 201, created.text
    dataset_id = created.json()["id"]
    path = f"/api/v1/datasets/{dataset_id}"
    prefix = f"datasets/{project_id}/{dataset_id}/"
    try:
        dataset = await db_session.get(TestDataset, dataset_id)
        # 暂缓第一个事务的 UPDATE，第二个会话可在它落库前提交相同的版本号。
        with pytest.raises(HTTPException) as conflict:
            async with _dataset_write(db_session, dataset, "版本冲突") as uploads:
                with db_session.no_autoflush:
                    _store_current_rows(dataset, rejected, "minio", uploaded_object_names=uploads)
                    pending = await _snapshot_dataset(
                        db_session,
                        dataset,
                        created_by=None,
                        change_type="update",
                        rows=rejected,
                        uploaded_object_names=uploads,
                    )
                assert pending.version == 2 and len(uploads) == 2
                winner = await async_client.patch(path, headers=auth_headers, json={"rows": committed})
                assert winner.status_code == 200, winner.text
        assert conflict.value.status_code == 409
        current = await db_session.get(TestDataset, dataset_id)
        versions = list(
            await db_session.scalars(
                select(TestDatasetVersion)
                .where(TestDatasetVersion.dataset_id == dataset_id)
                .order_by(TestDatasetVersion.version)
            )
        )
        assert rows_from_source(current) == committed
        assert [rows_from_source(version) for version in versions] == [original, committed]
        expected = {current.object_name, *(version.object_name for version in versions)}
        assert len(expected) == 3 and expected.isdisjoint(uploads)
        assert {item.object_name for item in list_objects(prefix)} == expected
    finally:
        await db_session.rollback()
        deleted = await async_client.delete(path, headers=auth_headers)
        assert deleted.status_code == 204, deleted.text
    assert not list_objects(prefix)
