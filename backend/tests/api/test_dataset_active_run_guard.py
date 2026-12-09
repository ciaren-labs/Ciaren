# SPDX-License-Identifier: AGPL-3.0-only
"""Purging a dataset unlinks its version files immediately (unlike soft-delete),
so a run still reading those files must block the purge (409) instead of racing
a mid-run filesystem error. Overridable with ?force=true. purge_expired() (the
retention sweep) defers instead of raising, since there's no caller to refuse."""

import asyncio
import io
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base, enable_sqlite_foreign_keys, get_db
from app.db.models.run import FlowRun
from app.main import app
from app.services import dataset_service, execution_service
from app.services.dataset_service import DatasetService


@pytest.fixture
async def isolated_requests(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    # Separate connections expose transaction visibility; the default in-memory
    # test fixture uses a single connection shared by all requests.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'concurrent.db'}", connect_args={"timeout": 0.2})
    enable_sqlite_foreign_keys(engine)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def request_db():
        async with factory() as session:
            yield session

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        monkeypatch.setitem(app.dependency_overrides, get_db, request_db)
        yield factory
    finally:
        await engine.dispose()


async def _upload(client: AsyncClient, name: str = "d.csv") -> dict:
    df = pd.DataFrame({"a": [1, 2, 3]})
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    r = await client.post("/api/datasets/upload", files={"file": (name, buf.getvalue(), "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()


async def _flow(client: AsyncClient, dataset_id: str, name: str = "f", *, runnable: bool = False, label=None) -> dict:
    graph = {
        "nodes": [{"id": "in1", "type": "fileInput", "data": {"config": {"dataset_id": dataset_id}}}],
        "edges": [],
    }
    if label is not None:
        graph["nodes"][0]["data"]["label"] = label
    if runnable:
        graph["nodes"].append({"id": "out", "type": "fileOutput", "data": {"config": {"path": "out.csv"}}})
        graph["edges"].append({"id": "e1", "source": "in1", "target": "out"})
    r = await client.post("/api/flows", json={"name": name, "graph_json": graph})
    assert r.status_code == 201, r.text
    return r.json()


async def _insert_active_run(db_session: AsyncSession, flow_id: str, dataset_id: str, status: str = "running") -> None:
    db_session.add(FlowRun(flow_id=flow_id, input_dataset_id=dataset_id, status=status))
    await db_session.commit()


async def test_purge_blocked_while_run_is_active(client: AsyncClient, db_session: AsyncSession) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"])
    await _insert_active_run(db_session, flow["id"], ds["id"])

    blocked = await client.delete(f"/api/datasets/{ds['id']}", params={"purge": True})
    assert blocked.status_code == 409
    assert flow["name"] in blocked.json()["detail"]

    forced = await client.delete(f"/api/datasets/{ds['id']}", params={"purge": True, "force": True})
    assert forced.status_code == 204


@pytest.mark.parametrize("delete_target", ["dataset", "flow", "dataset_during_resolution"])
async def test_deletion_blocked_while_worker_has_not_opened_dataset(
    client: AsyncClient,
    isolated_requests: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    delete_target: str,
) -> None:
    before_worker = asyncio.Event()
    resume = asyncio.Event()
    paths_resolved = asyncio.Event()
    resume_resolution = asyncio.Event()
    materialize = execution_service.materialize_sql_inputs
    resolve = execution_service.build_dataset_paths

    async def pause_after_resolving_paths(db, graph):
        result = await resolve(db, graph)
        paths_resolved.set()
        await resume_resolution.wait()
        return result

    async def pause_before_worker(db, graph, output_dir):
        before_worker.set()
        await resume.wait()
        return await materialize(db, graph, output_dir)

    try:
        monkeypatch.setattr(execution_service, "materialize_sql_inputs", pause_before_worker)
        if delete_target == "dataset_during_resolution":
            monkeypatch.setattr(execution_service, "build_dataset_paths", pause_after_resolving_paths)
            lock = asyncio.Lock()
            monkeypatch.setattr(dataset_service, "run_start_lock", lock, raising=False)
            monkeypatch.setattr(execution_service, "run_start_lock", lock, raising=False)
        ds = await _upload(client)
        flow = await _flow(client, ds["id"], runnable=True)
        async with isolated_requests() as session:
            input_path = await DatasetService(session).get_version_location(ds["id"], 1)
        original = input_path.read_bytes()
        target = f"/api/flows/{flow['id']}" if delete_target == "flow" else f"/api/datasets/{ds['id']}?purge=true"

        task = asyncio.create_task(client.post(f"/api/flows/{flow['id']}/runs", json={"engine": "pandas"}))
        try:
            transport = ASGITransport(app=app, raise_app_exceptions=False)
            async with AsyncClient(transport=transport, base_url=client.base_url) as deleter:
                if delete_target == "dataset_during_resolution":
                    await asyncio.wait_for(paths_resolved.wait(), timeout=5)
                    pending = asyncio.create_task(deleter.delete(target))
                    try:
                        # The purge cannot finish before the run has published its
                        # input references. SQLite would otherwise time out sooner.
                        done, _ = await asyncio.wait({pending}, timeout=0.5)
                        assert not done, "purge raced ahead of the active run's input references"
                    finally:
                        resume_resolution.set()
                        blocked = await asyncio.wait_for(pending, timeout=5)
                else:
                    await asyncio.wait_for(before_worker.wait(), timeout=5)
                    blocked = await deleter.delete(target)
            bytes_after_purge = input_path.read_bytes() if input_path.exists() else None
        finally:
            resume_resolution.set()
            resume.set()
            run = await asyncio.wait_for(task, timeout=5)

        assert bytes_after_purge == original, "a rejected purge must leave the input file intact"
        assert blocked.status_code == 409, blocked.text
        assert run.status_code == 201, run.text
        assert run.json()["status"] == "success", run.text
        allowed = await client.delete(target)
        assert allowed.status_code == 204, allowed.text
        assert input_path.exists() == (delete_target == "flow")
    finally:
        resume_resolution.set()
        resume.set()


@pytest.mark.parametrize("delete_target", ["flow", "lineage_dataset"])
async def test_run_rejects_reference_deleted_during_startup(
    client: AsyncClient,
    isolated_requests: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    delete_target: str,
) -> None:
    starting = asyncio.Event()
    resume = asyncio.Event()
    effective_timeout = execution_service.ExecutionService._effective_timeout

    async def pause_before_run_registration(service, data, schedule_id):
        starting.set()
        await resume.wait()
        return await effective_timeout(service, data, schedule_id)

    monkeypatch.setattr(execution_service.ExecutionService, "_effective_timeout", pause_before_run_registration)
    ds = await _upload(client)
    flow = await _flow(client, ds["id"], runnable=True)
    body = {"engine": "pandas"}
    deleted_id = flow["id"]
    target = f"/api/flows/{deleted_id}"
    if delete_target == "lineage_dataset":
        lineage = await _upload(client, name="lineage.csv")
        deleted_id = lineage["id"]
        body["input_dataset_id"] = deleted_id
        target = f"/api/datasets/{deleted_id}?purge=true"

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=client.base_url) as runner:
        task = asyncio.create_task(runner.post(f"/api/flows/{flow['id']}/runs", json=body))
        try:
            await asyncio.wait_for(starting.wait(), timeout=5)
            deleted = await asyncio.wait_for(client.delete(target), timeout=5)
            assert deleted.status_code == 204, deleted.text
        finally:
            resume.set()
            run = await asyncio.wait_for(task, timeout=5)

    assert run.status_code == 404, run.text
    assert deleted_id in run.json()["detail"]
    async with isolated_requests() as session:
        result = await session.execute(select(FlowRun.id).where(FlowRun.flow_id == flow["id"]))
        assert result.scalar_one_or_none() is None


async def test_run_returns_result_when_flow_is_deleted_after_terminal_commit(
    client: AsyncClient, isolated_requests: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"], runnable=True)
    committed = asyncio.Event()
    resume = asyncio.Event()
    commit = AsyncSession.commit

    async def pause_after_committing_run(session):
        terminal_run = any(
            isinstance(row, FlowRun) and row.status == "success" and row not in session.deleted
            for row in session.identity_map.values()
        )
        await commit(session)
        if terminal_run:
            committed.set()
            await resume.wait()

    monkeypatch.setattr(AsyncSession, "commit", pause_after_committing_run)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=client.base_url) as runner:
        task = asyncio.create_task(runner.post(f"/api/flows/{flow['id']}/runs", json={"engine": "pandas"}))
        try:
            await asyncio.wait_for(committed.wait(), timeout=5)
            deleted = await asyncio.wait_for(client.delete(f"/api/flows/{flow['id']}"), timeout=5)
            assert deleted.status_code == 204, deleted.text
        finally:
            resume.set()
            response = await asyncio.wait_for(task, timeout=5)

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "success"
    assert response.json()["flow_id"] == flow["id"]
    assert response.json()["finished_at"] is not None


@pytest.mark.parametrize("committed", [False, True], ids=["rolled_back", "lost_acknowledgement"])
async def test_failed_terminal_commit_does_not_leave_run_blocking_purge(
    client: AsyncClient,
    isolated_requests: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    committed: bool,
) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"], runnable=True)
    commit = AsyncSession.commit
    failed = False

    async def fail_one_terminal_commit(session):
        nonlocal failed
        if not failed and any(
            isinstance(row, FlowRun) and row.status == "success" for row in session.identity_map.values()
        ):
            if committed:
                await commit(session)
            else:
                await session.flush()
            failed = True
            raise SQLAlchemyError("test terminal commit failure")
        await commit(session)

    monkeypatch.setattr(AsyncSession, "commit", fail_one_terminal_commit)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=client.base_url) as runner:
        response = await runner.post(f"/api/flows/{flow['id']}/runs", json={"engine": "pandas"})
    assert failed
    assert response.status_code == 500, response.text
    async with isolated_requests() as session:
        result = await session.execute(select(FlowRun).where(FlowRun.flow_id == flow["id"]))
        run = result.scalar_one()
        assert run.status == ("success" if committed else "failed")
        assert run.finished_at is not None
    purged = await client.delete(f"/api/datasets/{ds['id']}?purge=true")
    assert purged.status_code == 204, purged.text


async def test_invalid_run_response_does_not_leave_run_blocking_purge(
    client: AsyncClient, isolated_requests: async_sessionmaker[AsyncSession]
) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"], runnable=True, label={"text": "Input"})
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=client.base_url) as runner:
        response = await runner.post(f"/api/flows/{flow['id']}/runs", json={"engine": "pandas"})
    assert response.status_code == 500, response.text
    async with isolated_requests() as session:
        result = await session.execute(select(FlowRun).where(FlowRun.flow_id == flow["id"]))
        run = result.scalar_one()
        assert run.status == "failed"
        assert run.finished_at is not None
    purged = await client.delete(f"/api/datasets/{ds['id']}?purge=true")
    assert purged.status_code == 204, purged.text


async def test_purge_blocked_by_multi_input_run_via_input_datasets_json(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # A join/concat flow's non-primary input only appears in input_datasets_json,
    # not input_dataset_id — the guard must check both.
    ds = await _upload(client)
    other = await _upload(client, name="other.csv")
    flow = await _flow(client, other["id"])
    db_session.add(
        FlowRun(
            flow_id=flow["id"],
            input_dataset_id=other["id"],
            input_datasets_json=[{"dataset_id": ds["id"], "version": 1}],
            status="running",
        )
    )
    await db_session.commit()

    blocked = await client.delete(f"/api/datasets/{ds['id']}", params={"purge": True})
    assert blocked.status_code == 409


async def test_purge_allowed_once_run_finishes(client: AsyncClient, db_session: AsyncSession) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"])
    await _insert_active_run(db_session, flow["id"], ds["id"], status="success")

    ok = await client.delete(f"/api/datasets/{ds['id']}", params={"purge": True})
    assert ok.status_code == 204

    # With FK enforcement ON, ondelete="SET NULL" clears the completed run's
    # input link instead of leaving it dangling (or blocking the purge).
    remaining = await db_session.execute(select(FlowRun.input_dataset_id).where(FlowRun.flow_id == flow["id"]))
    assert remaining.scalar_one() is None


async def test_soft_delete_not_blocked_by_active_run(client: AsyncClient, db_session: AsyncSession) -> None:
    # Soft-delete retains the files (restorable), so it's safe even mid-run —
    # only a purge (which unlinks files immediately) needs the guard.
    ds = await _upload(client)
    flow = await _flow(client, ds["id"])
    await _insert_active_run(db_session, flow["id"], ds["id"])

    ok = await client.delete(f"/api/datasets/{ds['id']}")
    assert ok.status_code == 204


async def test_purge_expired_defers_dataset_in_use_by_active_run(client: AsyncClient, db_session: AsyncSession) -> None:
    ds = await _upload(client)
    flow = await _flow(client, ds["id"])
    await _insert_active_run(db_session, flow["id"], ds["id"])

    soft = await client.delete(f"/api/datasets/{ds['id']}")
    assert soft.status_code == 204

    service = DatasetService(db_session)
    far_future = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=3650)
    purged = await service.purge_expired(now=far_future)
    assert purged == 0

    # Still there — the dataset was deferred, not silently dropped.
    get_ds = await client.get(f"/api/datasets/{ds['id']}")
    assert get_ds.status_code == 200
