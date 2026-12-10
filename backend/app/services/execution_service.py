# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
import logging
from collections.abc import Awaitable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import asc, desc, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import ExecutionMode
from app.core.exceptions import NotFoundError, ValidationError
from app.core.notifications import notify_in_background
from app.db.models.dataset import Dataset
from app.db.models.flow import Flow
from app.db.models.run import FlowRun
from app.engine.backends import available_engines
from app.engine.cancellation import (
    active_run_count,
    get_run_future,
    is_run_active,
    register_run,
    register_run_future,
    request_cancel,
    unregister_run,
)
from app.engine.executor import FlowExecutor, RunResult
from app.engine.graph import GraphValidationError, validate_graph, validate_node_configs
from app.engine.node_kinds import output_source_type
from app.engine.parameters import ParameterError, apply_parameters
from app.engine.process_pool import (
    defer_pool_recycle,
    get_process_pool,
    recycle_pool_if_pending,
    recycle_process_pool,
    run_graph_in_process,
)
from app.engine.run_context import run_context
from app.plugin_api.events import EventBus, Hook
from app.schemas.run import FlowRunCreate, FlowRunRead, FlowRunSummary, NodeDrift, RunDrift
from app.services.dataset_resolver import build_dataset_paths
from app.services.dataset_service import DatasetService, run_start_lock
from app.services.flow_revision import claim_revision, require_loaded_revision
from app.services.sql_resolver import materialize_sql_inputs, push_sql_outputs
from app.services.storage_resolver import materialize_storage_inputs, push_storage_outputs

logger = logging.getLogger("ciaren.execution")

# StrEnum members compare equal to their str value, so this works for `x in ...`
# checks against the raw EXECUTION_MODE setting string.
_EXECUTION_MODES = tuple(ExecutionMode)


def compute_node_drift(
    current_results: list[dict[str, Any]] | None,
    previous_results: list[dict[str, Any]] | None,
) -> tuple[list[NodeDrift], list[str], list[str]] | None:
    """Per-node schema/row-count drift between two runs' ``node_results_json``.

    Column comparison is an order-insensitive set diff (a column reorder is not
    a schema change). Only nodes that actually changed are reported, so the
    caller can keep the UI silent when nothing moved. Returns ``None`` when
    there is no previous run to compare against (its results are empty).

    Kept as a pure function for direct unit testing without a DB session.
    """
    current = current_results or []
    previous = previous_results or []
    if not previous:
        return None

    prev_by_id: dict[str, dict[str, Any]] = {}
    for r in previous:
        node_id = r.get("node_id")
        if isinstance(node_id, str):
            prev_by_id[node_id] = r
    cur_by_id: dict[str, dict[str, Any]] = {}
    for r in current:
        node_id = r.get("node_id")
        if isinstance(node_id, str):
            cur_by_id[node_id] = r

    def _cols(result: dict[str, Any] | None) -> set[str]:
        return set(result.get("columns") or []) if result else set()

    def _rows(result: dict[str, Any] | None) -> int | None:
        rows = result.get("rows") if result else None
        return rows if isinstance(rows, int) else None

    def _ran(result: dict[str, Any]) -> bool:
        # Results stored before node status was recorded have no "status" key.
        return bool(result.get("status", "success") == "success")

    nodes: list[NodeDrift] = []
    for node_id, cur in cur_by_id.items():
        prev = prev_by_id.get(node_id)
        if prev is None:
            continue  # reported in nodes_added below
        if not (_ran(prev) and _ran(cur)):
            continue  # a node a failed run never reached has no schema to compare
        prev_cols = _cols(prev)
        cur_cols = _cols(cur)
        columns_added = sorted(cur_cols - prev_cols)
        columns_removed = sorted(prev_cols - cur_cols)
        rows_before = _rows(prev)
        rows_after = _rows(cur)
        rows_delta = rows_after - rows_before if rows_before is not None and rows_after is not None else None
        if not columns_added and not columns_removed and rows_delta in (None, 0):
            continue  # nothing changed for this node — stay silent
        nodes.append(
            NodeDrift(
                node_id=node_id,
                label=cur.get("label"),
                rows_before=rows_before,
                rows_after=rows_after,
                rows_delta=rows_delta,
                columns_added=columns_added,
                columns_removed=columns_removed,
            )
        )

    nodes_added = sorted(set(cur_by_id) - set(prev_by_id))
    nodes_removed = sorted(set(prev_by_id) - set(cur_by_id))
    if not nodes and not nodes_added and not nodes_removed:
        return None
    return nodes, nodes_added, nodes_removed


class ExecutionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()

    async def run(
        self,
        flow_id: str,
        data: FlowRunCreate,
        *,
        schedule_id: str | None = None,
        trigger: str = "manual",
        webhook_idempotency_key: str | None = None,
    ) -> FlowRunRead:
        flow = await self._get_flow(flow_id)
        # The snapshot below must be the graph of the revision claimed under the lock.
        require_loaded_revision(flow.updated_at, data.expected_revision)

        if flow.is_disabled:
            raise ValidationError("This flow is disabled and cannot be run.")

        self._guard_ml_enabled(flow.graph_json)

        # Engine precedence: explicit run request > the flow's saved editor
        # preference (graph_json.engine) > the global default. Honoring the saved
        # preference means a flow built/tested on pandas runs on pandas.
        graph_engine = flow.graph_json.get("engine") if isinstance(flow.graph_json, dict) else None
        engine = data.engine or graph_engine or self.settings.DEFAULT_ENGINE
        if engine not in available_engines():
            raise ValidationError(f"Unknown engine '{engine}'. Available: {', '.join(available_engines())}.")

        execution_mode = self.settings.EXECUTION_MODE
        if execution_mode not in _EXECUTION_MODES:
            raise ValidationError(f"Unknown execution mode '{execution_mode}'. Allowed: {', '.join(_EXECUTION_MODES)}.")

        # Resolve flow parameters into a concrete graph *before* creating the run,
        # so a bad override (unknown name, wrong type) is a clean 400 rather than a
        # failed run. Everything downstream — materialization, the executor, code
        # registration — runs on `graph`, the fully-substituted copy.
        try:
            graph, param_values = apply_parameters(flow.graph_json, data.parameters or {})
        except ParameterError as exc:
            raise ValidationError(str(exc)) from exc

        # Fail fast on a graph that cannot execute: a wiring or node-config
        # error is a clean 400 *before* a run row exists and before any
        # dataset / SQL input is materialized. The executor re-checks both, so
        # the process-mode worker is covered independently of this shortcut.
        try:
            validate_graph(graph)
            validate_node_configs(graph)
        except GraphValidationError as exc:
            raise ValidationError(str(exc)) from exc

        run = FlowRun(
            flow_id=flow_id,
            input_dataset_id=data.input_dataset_id,
            engine=engine,
            trigger=trigger,
            schedule_id=schedule_id,
            status="running",
            started_at=datetime.now(UTC).replace(tzinfo=None),
            # Snapshot the graph at trigger time: the flow can be edited later, but a
            # run (especially an ML training run) must stay reproducible. This is the
            # *resolved* graph (parameters substituted) — exactly what executed.
            graph_snapshot_json=graph,
            parameters_json=param_values or None,
            webhook_idempotency_key=webhook_idempotency_key,
        )
        timeout = await self._effective_timeout(data, schedule_id)
        flow_name = flow.name
        response: FlowRunRead
        cancel_event = None
        # Initialized before the try: the exception handlers consult it, and a
        # failure during input materialization (before the compute is even
        # submitted) must not turn into a NameError inside the handler.
        compute_finished = False
        # The concurrent.futures future backing a process-mode compute; the
        # timeout/cancel paths use it to tell a queued task (safely cancellable,
        # no pool recycle needed) from one already hogging a worker.
        cf_future: Any = None
        resolved_versions: list[dict[str, Any]] | None = None

        try:
            async with run_start_lock:
                # Claim the client's revision under the lock: the conditional UPDATE
                # takes SQLite's writer lock, so claiming first and then waiting here
                # could block another holder that needs to write until it times out.
                await claim_revision(self.db, flow_id, data.expected_revision)
                # Deletion can win while this request prepares its graph snapshot.
                # Read current rows, even on a database using a repeatable-read snapshot.
                flow_row = await self.db.execute(select(Flow.project_id).where(Flow.id == flow_id).with_for_update())
                project_id = flow_row.scalar_one_or_none()
                if project_id is None:
                    raise NotFoundError("Flow", flow_id)
                # An explicit dataset ID records lineage even when it is separate from
                # the graph inputs. It must still exist in the flow's project.
                if data.input_dataset_id is not None:
                    dataset_row = await self.db.execute(
                        select(Dataset.project_id).where(Dataset.id == data.input_dataset_id).with_for_update()
                    )
                    dataset_project_id = dataset_row.scalar_one_or_none()
                    if dataset_project_id is None:
                        raise NotFoundError("Dataset", data.input_dataset_id)
                    if dataset_project_id != project_id:
                        raise ValidationError(
                            f"input_dataset_id '{data.input_dataset_id}' is not in this flow's project."
                        )
                self.db.add(run)
                # A duplicate webhook key fails before registration or work. The
                # webhook route catches the IntegrityError and returns the winner.
                await self.db.flush()
                # Cancellation must be registered before any input preparation.
                cancel_event = register_run(run.id)

                dataset_paths, resolved_versions = await build_dataset_paths(self.db, graph)
                run.input_datasets_json = resolved_versions
                # Keep runs filterable by dataset when no override was provided.
                if run.input_dataset_id is None and resolved_versions:
                    run.input_dataset_id = resolved_versions[0]["dataset_id"]
                # Publish every resolved input before the purge can check active
                # runs and before the worker can start opening files.
                try:
                    await self.db.commit()
                except SQLAlchemyError:
                    unregister_run(run.id)
                    cancel_event = None
                    await self.db.rollback()
                    raise

            output_dir = Path(self.settings.DATA_DIR) / "outputs" / run.id
            output_dir.mkdir(parents=True, exist_ok=True)
            # Read any SQL inputs live (in this async parent, which holds the DB
            # session + secrets) and snapshot them to parquet, so the off-loop
            # executor only ever touches plain files.
            sql_input_paths = await materialize_sql_inputs(self.db, graph, output_dir)
            storage_input_paths = await materialize_storage_inputs(self.db, graph, output_dir)
            # The executor is synchronous (pandas/polars compute); offload it off
            # the event loop so it never blocks — keeping the API responsive while
            # a manual or scheduled run is in flight. It takes no DB session, so
            # running it off-loop (in a thread or a separate process) is safe.
            # Context ML nodes read to tag MLflow runs (back-pointers + dataset link).
            dataset_ids: list[str] = [v["dataset_id"] for v in resolved_versions]
            # The MLflow connection is the source of truth for the tracking URI;
            # resolve it here (DB available) and carry it into the off-loop worker.
            tracking_uri = await self._resolve_tracking_uri()
            if data.expected_revision is not None:
                # Release metadata reads before off-loop work. In particular,
                # autoflush must not hold a SQLite writer lock during compute.
                await self.db.commit()
            ctx_data: dict[str, Any] = {
                "flow_id": flow_id,
                "run_id": run.id,
                "dataset_ids": dataset_ids,
                "tracking_uri": tracking_uri,
            }
            # Plugin event bus: graph-level hooks fire for every run; node-level
            # hooks only in thread mode (a process worker can't reach parent
            # subscribers, so the bus is passed to the in-process executor only).
            events = self._event_bus()
            if events is not None:
                events.emit(
                    Hook.before_graph_execute, flow_id=flow_id, run_id=run.id, engine=engine, mode=execution_mode
                )

            compute: Awaitable[RunResult]
            if execution_mode == "process":
                # True multi-core parallelism: the GIL is not shared across
                # processes. Only the picklable compute crosses the boundary.
                # ContextVars don't cross processes, so pass the context explicitly.
                from app.core.runtime_settings import get_active_overrides
                from app.plugins import plugin_state_generation

                if cancel_event.is_set():
                    # A cancel arrived while inputs were still materializing —
                    # before the compute was ever submitted to the pool, so
                    # cancel() (finding no future registered yet) already
                    # recorded the request without touching the pool. There is
                    # nothing to abandon or recycle here either; skip the
                    # submission entirely rather than run a graph that was
                    # already cancelled.
                    compute = asyncio.sleep(0, result=RunResult({}, [], None, cancelled=True))
                else:
                    # Submitted directly (not via run_in_executor) so the underlying
                    # future is ours to track: the cancel endpoint can then cancel a
                    # QUEUED run without recycling the pool, and the timeout path
                    # can skip the recycle when the task never started.
                    cf_future = get_process_pool().submit(
                        run_graph_in_process,
                        graph,
                        dataset_paths,
                        output_dir,
                        engine,
                        sql_input_paths,
                        storage_input_paths,
                        ctx_data,
                        get_active_overrides(),
                        # Lets a reused worker detect a plugin reload (permission
                        # revocation, disable) and re-sync before executing.
                        plugin_state_generation(),
                    )
                    register_run_future(run.id, cf_future)
                    compute = asyncio.wrap_future(cf_future)
            else:
                compute = asyncio.to_thread(
                    FlowExecutor(events=events).run_with_results,
                    graph,
                    dataset_paths,
                    output_dir,
                    engine_name=engine,
                    sql_input_paths=sql_input_paths,
                    storage_input_paths=storage_input_paths,
                    cancel_event=cancel_event,
                )

            # to_thread copies this context into the worker thread (thread mode);
            # process mode re-establishes it from ctx_data inside the worker.
            with run_context(flow_id=flow_id, run_id=run.id, dataset_ids=dataset_ids, tracking_uri=tracking_uri):
                if timeout > 0:
                    result = await asyncio.wait_for(compute, timeout=timeout)
                else:
                    result = await compute
            compute_finished = True

            run.node_results_json = [r.as_dict() for r in result.node_results]
            if result.cancelled:
                run.status = "cancelled"
                run.error_message = "Cancelled by user."
                run.logs_json = [{"level": "info", "message": "Run cancelled by user."}]
            elif result.error is None:
                # Deliver SQL sinks before declaring success — a write failure
                # must fail the run (the output never reached the database).
                await push_sql_outputs(self.db, graph, result.output_paths)
                await push_storage_outputs(self.db, graph, result.output_paths)
                run.status = "success"
                # Store a path relative to the outputs dir so we never leak the
                # absolute server filesystem layout in API responses.
                run.output_location = (
                    f"{run.id}/{next(iter(result.output_paths.values())).name}" if result.output_paths else None
                )
                elapsed_ms = None
                if run.started_at:
                    elapsed = datetime.now(UTC).replace(tzinfo=None) - run.started_at
                    elapsed_ms = round(elapsed.total_seconds() * 1000, 2)
                run.logs_json = [
                    {
                        "level": "info",
                        "message": (f"Flow executed in {elapsed_ms} ms, wrote {len(result.output_paths)} output(s)"),
                        "duration_ms": elapsed_ms,
                    },
                    {
                        "level": "info",
                        "message": "Resolved dataset versions",
                        "versions": resolved_versions,
                    },
                ]
                # Register named output nodes as reusable output datasets (best-effort).
                if result.output_paths:
                    dataset_service = DatasetService(self.db)
                    graph_nodes = (graph or {}).get("nodes", [])
                    registration_warnings: list[dict[str, Any]] = []
                    for node_id, out_path in result.output_paths.items():
                        node = next((n for n in graph_nodes if n["id"] == node_id), None)
                        if node:
                            config = node.get("data", {}).get("config", {})
                            dataset_name = (config.get("dataset_name") or "").strip()
                            if dataset_name:
                                # The local copy's format: the fileOutput format, or
                                # Parquet for the SQL/storage outputs.
                                src_type = output_source_type(node.get("type", ""), config)
                                try:
                                    # Savepoint so a DB-level failure (e.g. an
                                    # IntegrityError while flushing the new dataset
                                    # version) rolls back ONLY this registration and
                                    # leaves the shared session usable — otherwise the
                                    # finalizing commit below would hit a broken
                                    # transaction and the run's success would be lost.
                                    async with self.db.begin_nested():
                                        await dataset_service.register_output(
                                            name=dataset_name,
                                            source_type=src_type,
                                            file_path=out_path,
                                            project_id=flow.project_id,
                                            run_id=run.id,
                                        )
                                except Exception as exc:  # noqa: BLE001 - never fail a run on this
                                    # The run succeeded and the file exists; only the
                                    # convenience "reusable dataset" record failed. Don't
                                    # silently drop it — a missing output dataset with no
                                    # explanation is baffling. Log the full detail
                                    # server-side, and surface a short warning on the run.
                                    logger.warning(
                                        "Output dataset registration failed (run=%s node=%s dataset=%r): %s",
                                        run.id,
                                        node_id,
                                        dataset_name,
                                        exc,
                                        exc_info=True,
                                    )
                                    # Cap the echoed detail: an exception can embed an
                                    # absolute server path or megabytes of parse data —
                                    # keep the run-visible message bounded (full detail
                                    # stays in the server log above).
                                    detail = str(exc)[:300]
                                    registration_warnings.append(
                                        {
                                            "level": "warning",
                                            "message": (
                                                f"Output '{dataset_name}' was written but could not be "
                                                f"registered as a reusable dataset: {detail}"
                                            ),
                                            "node_id": node_id,
                                        }
                                    )
                    if registration_warnings:
                        # Reassign (not in-place append): a JSON column isn't mutation-tracked,
                        # so an in-place .append wouldn't be persisted on commit.
                        run.logs_json = (run.logs_json or []) + registration_warnings
            else:
                run.status = "failed"
                run.error_message = result.error
                run.logs_json = [{"level": "error", "message": result.error}]
        except asyncio.TimeoutError:
            if cancel_event is None:
                raise
            # In process mode, drop the pool so the abandoned worker doesn't starve
            # later runs; in thread mode the thread keeps running but the run is
            # abandoned and the event loop is freed.
            if execution_mode == "process":
                if cf_future is not None and (cf_future.cancelled() or cf_future.cancel()):
                    # The task never started (it was still queued behind other
                    # runs): cancelling it freed its slot — no worker is hung,
                    # so the pool needs no recycling at all.
                    pass
                # Recycling shuts the shared pool down with cancel_futures=True,
                # which would abort every OTHER in-flight process run too. Only
                # recycle immediately when this run is the last one active;
                # otherwise defer it to the last run's finalizer (the hung
                # worker keeps its slot until then, but innocent runs survive).
                elif active_run_count() <= 1:
                    recycle_process_pool()
                else:
                    defer_pool_recycle()
            if cancel_event.is_set():
                # The user cancelled and the deadline fired in the same window:
                # honor the deliberate stop (and don't page the operator).
                run.status = "cancelled"
                run.error_message = "Cancelled by user."
                run.logs_json = [{"level": "info", "message": "Run cancelled by user."}]
            else:
                run.status = "failed"
                run.error_message = f"Run exceeded the {timeout}s time limit and was abandoned."
                run.logs_json = [{"level": "error", "message": run.error_message}]
        except asyncio.CancelledError:
            if cancel_event is None:
                raise
            # Two distinct sources land here. (1) The surrounding task was
            # hard-cancelled: the scheduler's shutdown grace expired, or the
            # server is stopping mid-request. (2) A *queued* process-mode task
            # was cancelled by the cancel endpoint (its pool future never
            # started, so awaiting it raises CancelledError without the task
            # itself being cancelled). `except Exception` doesn't catch either
            # (CancelledError is a BaseException), so without this branch the
            # finally below would commit the row still status="running" — stuck
            # there until the next boot's orphan recovery, or forever if the
            # scheduler is stopped and restarted without a process restart.
            # "Queued-future cancel" only when the surrounding task itself has
            # no cancellation pending (cancelling() == 0) — a shutdown hard-
            # cancel of a still-queued run cancels BOTH, and must keep
            # propagating as a task cancellation.
            task = asyncio.current_task()
            future_cancelled = (
                cf_future is not None
                and cf_future.cancelled()
                and not compute_finished
                and (task is None or task.cancelling() == 0)
            )
            if cancel_event.is_set() and not compute_finished:
                # Shutdown asked in-flight runs to stop (request_cancel_all) or
                # the user cancelled: a deliberate stop.
                run.status = "cancelled"
                run.error_message = "Cancelled by user." if future_cancelled else "Run stopped by server shutdown."
                run.logs_json = [{"level": "info", "message": run.error_message}]
            else:
                run.status = "failed"
                run.error_message = "Run was interrupted before it finished."
                run.logs_json = [{"level": "error", "message": run.error_message}]
            if not future_cancelled:
                # A real task cancellation must keep propagating (the finally
                # commits first). The queued-future case is swallowed instead:
                # this task was never cancelled, so the caller (API route or
                # scheduler) gets the finalized cancelled run back normally.
                raise
        except Exception as exc:  # noqa: BLE001 - capture any failure on the run record
            if cancel_event is None:
                raise
            if cancel_event.is_set() and not compute_finished:
                # Process-mode cancel recycles the pool under the worker; the
                # resulting BrokenProcessPool/cancelled future is the cancel
                # taking effect, not a failure. Scoped to the compute phase: a
                # SQL/storage sink failure AFTER a successful compute is a real
                # data-delivery failure and must never be masked as a cancel.
                run.status = "cancelled"
                run.error_message = "Cancelled by user."
                run.logs_json = [{"level": "info", "message": "Run cancelled by user."}]
            else:
                run.status = "failed"
                run.error_message = str(exc)
                run.logs_json = [{"level": "error", "message": str(exc)}]
        finally:
            if cancel_event is not None:
                run_id = run.id
                unregister_run(run_id)
                # Honor a recycle another run's timeout deferred (see above): once
                # this was the last active run, the pool can be swapped safely.
                # Unconditional (not gated on execution_mode) so a runtime switch
                # to thread mode can't strand a pending recycle; no-op when clear.
                recycle_pool_if_pending()
                finished_at = datetime.now(UTC).replace(tzinfo=None)
                run.finished_at = finished_at
                events = self._event_bus()
                try:
                    await self.db.flush()
                    response = FlowRunRead.model_validate(run)
                    await self.db.commit()
                except (SQLAlchemyError, PydanticValidationError):
                    await self._record_finalization_failure(run_id, finished_at)
                    raise
                if events is not None:
                    events.emit(Hook.after_graph_execute, flow_id=flow_id, run_id=run_id, status=response.status)
                if response.status == "failed":
                    notify_in_background(
                        "run_failed",
                        {
                            "flow_id": flow_id,
                            "flow_name": flow_name,
                            "run_id": run_id,
                            "trigger": trigger,
                            "engine": engine,
                            # Capped: a node error can embed megabytes of data.
                            "error": (response.error_message or "")[:2000],
                        },
                    )

        return response

    async def _record_finalization_failure(self, run_id: str, finished_at: datetime) -> None:
        """Release active-run references when saving the execution result fails."""
        message = "The run result could not be saved."
        try:
            await self.db.rollback()
            # A lost commit acknowledgement can leave a successfully persisted
            # terminal result. Only repair a row that still says it is running.
            await self.db.execute(
                update(FlowRun)
                .where(FlowRun.id == run_id, FlowRun.status == "running")
                .values(
                    status="failed",
                    finished_at=finished_at,
                    error_message=message,
                    logs_json=[{"level": "error", "message": message}],
                )
            )
            await self.db.commit()
        except SQLAlchemyError:
            logger.exception("Could not record finalization failure for run %s", run_id)

    async def get(self, run_id: str) -> FlowRunRead:
        result = await self.db.execute(select(FlowRun).where(FlowRun.id == run_id))
        run = result.scalar_one_or_none()
        if run is None:
            raise NotFoundError("FlowRun", run_id)
        read = FlowRunRead.model_validate(run)
        read.drift = await self._drift_for_run(run)
        return read

    async def _previous_run_for_drift(self, run: FlowRun) -> FlowRun | None:
        """The most recently created earlier run of the same flow.

        Used as the drift baseline. Runs that recorded no node results (e.g.
        cancelled before any node finished, or concurrent runs still executing
        with nothing written yet) are skipped downstream because they are not a
        meaningful baseline — so a first run with recorded results, or a run
        whose predecessor produced nothing, shows no diff.
        """
        stmt = (
            select(FlowRun)
            .where(
                FlowRun.flow_id == run.flow_id,
                FlowRun.id != run.id,
                FlowRun.created_at < run.created_at,
            )
            .order_by(desc(FlowRun.created_at), desc(FlowRun.id))
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def _drift_for_run(self, run: FlowRun) -> RunDrift | None:
        """This run's per-node diff vs the previous run of the same flow, or
        ``None`` on a flow's first run (nothing to compare against)."""
        previous = await self._previous_run_for_drift(run)
        if previous is None:
            return None
        drift = compute_node_drift(run.node_results_json, previous.node_results_json)
        if drift is None:
            return None
        nodes, nodes_added, nodes_removed = drift
        return RunDrift(
            previous_run_id=previous.id,
            previous_run_created_at=previous.created_at,
            nodes=nodes,
            nodes_added=nodes_added,
            nodes_removed=nodes_removed,
        )

    async def find_by_webhook_idempotency_key(self, flow_id: str, key: str) -> FlowRunRead | None:
        """The run a prior webhook trigger with this Idempotency-Key produced,
        if any — lets the webhook route return it instead of starting a
        duplicate on a client retry."""
        result = await self.db.execute(
            select(FlowRun).where(FlowRun.flow_id == flow_id, FlowRun.webhook_idempotency_key == key)
        )
        run = result.scalar_one_or_none()
        return FlowRunRead.model_validate(run) if run is not None else None

    async def cancel(self, run_id: str) -> dict[str, str]:
        """Request cancellation of a running run.

        Thread mode stops cooperatively at the next node boundary. Process mode:
        a run still materializing its inputs (no pool future yet) or still
        queued behind another task is cancelled directly — no pool is touched
        in either case; a task already executing in a worker abandons the
        worker like the timeout path does — recycling the pool, which is only
        safe when no other run shares it. The run's own task finalizes the row
        with status "cancelled"."""
        result = await self.db.execute(select(FlowRun).where(FlowRun.id == run_id))
        run = result.scalar_one_or_none()
        if run is None:
            raise NotFoundError("FlowRun", run_id)
        if run.status != "running":
            raise ValidationError(f"Only running runs can be cancelled (this one is '{run.status}').")
        # All refusal paths run BEFORE the cancel event is set: a refused
        # cancel must leave no trace, or the still-running run would later
        # record a genuine timeout/failure as "cancelled" (and skip the
        # failure webhook).
        if not is_run_active(run_id):
            # A "running" row with no in-process worker can only be a stale row
            # (e.g. the finalizer lost a race with this request); the scheduler's
            # startup recovery handles crash leftovers. Report honestly.
            raise ValidationError("This run is not executing anymore; refresh to see its final status.")
        if self.settings.EXECUTION_MODE == "process":
            future = get_run_future(run_id)
            if future is None:
                # Still materializing inputs (SQL/storage snapshots, dataset
                # resolution): nothing has been submitted to the pool yet, so
                # there is nothing to abandon or recycle — always safe, even
                # with other runs active. The run loop checks this event right
                # before submitting and skips the submission entirely when
                # it's already set.
                request_cancel(run_id)
                return {"run_id": run_id, "status": "cancelling"}
            if future.cancel():
                # The task was still queued (e.g. behind a hung worker): the
                # future cancel frees it without touching the pool, so this is
                # safe under concurrent runs too. The event records the
                # deliberate stop for the run's finalizer.
                request_cancel(run_id)
                return {"run_id": run_id, "status": "cancelling"}
            if active_run_count() > 1:
                # The task is already executing in a worker, which can't see
                # the event; the only lever is recycling the shared pool (like
                # the timeout path). That would abort every OTHER in-flight
                # process run too — refuse instead of silently failing
                # innocent runs.
                raise ValidationError(
                    "Cannot cancel: other runs share the process pool and would be aborted "
                    "with it. Wait for them to finish, or switch to thread execution mode."
                )
        if not request_cancel(run_id):
            # The finalizer won the race between the check above and here.
            raise ValidationError("This run is not executing anymore; refresh to see its final status.")
        if self.settings.EXECUTION_MODE == "process":
            recycle_process_pool()
        return {"run_id": run_id, "status": "cancelling"}

    async def retry(self, run_id: str) -> FlowRunRead:
        """Re-run a previous run's flow with the same config (engine + input),
        producing a brand-new run (new id). It executes the flow's *current* graph,
        so a fixed flow is picked up; the original run is left untouched."""
        result = await self.db.execute(select(FlowRun).where(FlowRun.id == run_id))
        original = result.scalar_one_or_none()
        if original is None:
            raise NotFoundError("FlowRun", run_id)
        body = FlowRunCreate(
            engine=original.engine,
            input_dataset_id=original.input_dataset_id,
            parameters=original.parameters_json,
        )
        return await self.run(original.flow_id, body, trigger="retry")

    _SORT_FIELDS = {
        "created_at": FlowRun.created_at,
        "started_at": FlowRun.started_at,
        "status": FlowRun.status,
    }

    async def list_runs(
        self,
        flow_id: str | None = None,
        project_id: str | None = None,
        dataset_id: str | None = None,
        schedule_id: str | None = None,
        status: str | None = None,
        started_after: datetime | None = None,
        started_before: datetime | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        limit: int = 100,
        offset: int = 0,
    ) -> list[FlowRunSummary]:
        sort_col = self._SORT_FIELDS.get(sort_by, FlowRun.created_at)
        order_fn = asc if sort_order == "asc" else desc
        stmt = (
            select(FlowRun, Flow.name, Flow.project_id)
            .join(Flow, Flow.id == FlowRun.flow_id, isouter=True)
            .order_by(order_fn(sort_col))
        )
        if flow_id is not None:
            stmt = stmt.where(FlowRun.flow_id == flow_id)
        if project_id is not None:
            stmt = stmt.where(Flow.project_id == project_id)
        if dataset_id is not None:
            stmt = stmt.where(FlowRun.input_dataset_id == dataset_id)
        if schedule_id is not None:
            stmt = stmt.where(FlowRun.schedule_id == schedule_id)
        if status is not None:
            stmt = stmt.where(FlowRun.status == status)
        if started_after is not None:
            stmt = stmt.where(FlowRun.started_at >= started_after)
        if started_before is not None:
            stmt = stmt.where(FlowRun.started_at <= started_before)
        stmt = stmt.offset(offset).limit(limit)

        result = await self.db.execute(stmt)
        return [
            FlowRunSummary(
                id=run.id,
                flow_id=run.flow_id,
                flow_name=flow_name,
                project_id=flow_project_id,
                input_dataset_id=run.input_dataset_id,
                input_datasets=run.input_datasets_json,
                status=run.status,
                engine=run.engine,
                trigger=run.trigger,
                schedule_id=run.schedule_id,
                output_location=run.output_location,
                started_at=run.started_at,
                finished_at=run.finished_at,
                created_at=run.created_at,
            )
            for run, flow_name, flow_project_id in result.all()
        ]

    # -- Internals ------------------------------------------------------

    def _event_bus(self) -> EventBus | None:
        """The process-wide plugin event bus, or None if the plugin layer can't be
        reached.

        Best-effort: never let plugin wiring break a run. The returned bus is cheap
        to emit on when nothing is listening (``EventBus.emit`` returns early with no
        subscribers), so the common no-plugin path costs only that early return.
        """
        try:
            from app.plugins import get_registry

            return get_registry().events
        except Exception:  # noqa: BLE001 — plugin layer must never break execution
            return None

    def _guard_ml_enabled(self, graph: dict[str, Any] | None) -> None:
        """Reject running a graph that uses ML nodes when the ML extension is off.
        Shared with the preview path — see :func:`guard_graph_ml_enabled`."""
        from app.ml.availability import guard_graph_ml_enabled

        guard_graph_ml_enabled(graph)

    async def _resolve_tracking_uri(self) -> str | None:
        """The MLflow tracking URI to use for this run (connection > setting).

        Returns None when ML isn't installed so the run never depends on MLflow.
        """
        try:
            from app.ml.tracking import resolve_tracking_uri
        except Exception:  # noqa: BLE001 - [ml] not installed
            return None
        try:
            return await resolve_tracking_uri(self.db)
        except Exception:  # noqa: BLE001 - never let MLflow config block a run
            return None

    async def _effective_timeout(self, data: FlowRunCreate, schedule_id: str | None) -> int:
        """Resolve the run timeout (seconds, 0 = no limit) by precedence:
        explicit per-run override > the schedule's override > the global setting."""
        if data.timeout_seconds is not None:
            return data.timeout_seconds
        if schedule_id is not None:
            from app.db.models.schedule import Schedule

            result = await self.db.execute(select(Schedule.run_timeout_seconds).where(Schedule.id == schedule_id))
            schedule_timeout = result.scalar_one_or_none()
            if schedule_timeout is not None:
                return schedule_timeout
        return self.settings.RUN_TIMEOUT_SECONDS

    async def _get_flow(self, flow_id: str) -> Flow:
        result = await self.db.execute(select(Flow).where(Flow.id == flow_id))
        flow = result.scalar_one_or_none()
        if flow is None:
            raise NotFoundError("Flow", flow_id)
        return flow
