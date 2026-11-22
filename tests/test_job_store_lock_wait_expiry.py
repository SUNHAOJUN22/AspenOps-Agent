from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aspenops_nexus.scheduler import JobStore

OPERATIONS = (
    "mark_running",
    "heartbeat",
    "append_progress",
    "complete",
    "finalize_cancelled",
    "fail",
    "retry_or_fail",
)


def _invoke(store: JobStore, job_id: str, operation: str, bundle: Path) -> bool | str:
    if operation == "mark_running":
        return store.mark_running(job_id, "worker-a", lease_s=60)
    if operation == "heartbeat":
        return store.heartbeat(job_id, "worker-a", lease_s=60)
    if operation == "append_progress":
        return store.append_progress(job_id, [{"fixture": "late"}], 0, owner="worker-a")
    if operation == "complete":
        return store.complete(job_id, [{"fixture": "late"}], bundle, owner="worker-a")
    if operation == "finalize_cancelled":
        return store.finalize_cancelled(job_id, [{"fixture": "late"}], owner="worker-a")
    if operation == "fail":
        return store.fail(job_id, "late failure", owner="worker-a")
    if operation == "retry_or_fail":
        return store.retry_or_fail(
            job_id, "late failure", "fixture", retryable=True, owner="worker-a"
        )
    raise AssertionError(operation)


def _while_blocked(
    store: JobStore,
    lock_kind: str,
    invoke: Callable[[], bool | str],
    update: Callable[[sqlite3.Connection], None],
    monkeypatch: pytest.MonkeyPatch,
) -> bool | str:
    entering = threading.Event()
    result: list[bool | str] = []
    errors: list[BaseException] = []

    def execute() -> None:
        try:
            result.append(invoke())
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=execute)
    original_lock = store._lock
    original_connect = store._connect

    def observed_connection() -> sqlite3.Connection:
        connection = original_connect()

        def trace(statement: str) -> None:
            if statement.strip().upper().startswith("BEGIN"):
                entering.set()

        connection.set_trace_callback(trace)
        return connection

    class ObservedLock:
        def __enter__(self) -> None:
            entering.set()
            original_lock.acquire()

        def __exit__(self, *exc: Any) -> None:
            original_lock.release()

    with closing(sqlite3.connect(store.path)) as blocker:
        if lock_kind == "sqlite":
            monkeypatch.setattr(store, "_connect", observed_connection)
            blocker.execute("BEGIN IMMEDIATE")
        else:
            assert lock_kind == "local"
            monkeypatch.setattr(store, "_lock", ObservedLock())
            original_lock.acquire()
        try:
            worker.start()
            assert entering.wait(5), "writer did not reach the held lock"
            update(blocker)
            blocker.commit()
        finally:
            blocker.rollback()
            if lock_kind == "local":
                original_lock.release()
            worker.join(5)
    assert not worker.is_alive(), "writer remained blocked after lock release"
    assert not errors, errors
    assert len(result) == 1
    return result[0]


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("lock_kind", ("sqlite", "local"))
def test_lease_expired_while_waiting_for_write_lock_cannot_mutate_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str, lock_kind: str
) -> None:
    store = JobStore(tmp_path / "jobs.sqlite3")
    job_id = store.create({"fixture": "lease-lock-wait"}, max_attempts=2)
    assert store.claim_next("worker-a", lease_s=60) is not None
    if operation != "mark_running":
        assert store.mark_running(job_id, "worker-a", lease_s=60)
    if operation == "finalize_cancelled":
        assert store.cancel(job_id, grace_s=60)
    before = store.get(job_id)
    assert before is not None
    events_before = store.events(job_id)
    expired_at: list[str] = []

    def expire(connection: sqlite3.Connection) -> None:
        # The old implementation already sampled its clock when this write
        # becomes possible. The operation can acquire its lock only afterwards.
        expired_at.append(datetime.now(UTC).isoformat())
        connection.execute(
            "UPDATE jobs SET lease_expires_at=? WHERE job_id=?", (expired_at[0], job_id)
        )

    result = _while_blocked(
        store,
        lock_kind,
        lambda: _invoke(store, job_id, operation, tmp_path / "bundle.zip"),
        expire,
        monkeypatch,
    )

    assert result == ("lease_lost" if operation == "retry_or_fail" else False)
    assert store.get(job_id) == {**before, "lease_expires_at": expired_at[0]}
    assert store.events(job_id) == events_before


@pytest.mark.parametrize("lock_kind", ("sqlite", "local"))
def test_live_lease_can_still_heartbeat_after_waiting_for_write_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lock_kind: str
) -> None:
    store = JobStore(tmp_path / "jobs.sqlite3")
    job_id = store.create({"fixture": "live-lock-wait"})
    assert store.claim_next("worker-a", lease_s=60) is not None
    assert store.mark_running(job_id, "worker-a", lease_s=60)

    result = _while_blocked(
        store,
        lock_kind,
        lambda: store.heartbeat(job_id, "worker-a", lease_s=60),
        lambda connection: None,
        monkeypatch,
    )

    assert result is True
    record = store.get(job_id)
    assert record is not None
    assert record["status"] == "running"
    assert record["lease_owner"] == "worker-a"
    assert record["lease_expires_at"] > datetime.now(UTC).isoformat()
