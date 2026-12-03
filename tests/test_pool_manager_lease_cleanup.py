from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from aspenops_nexus.pool_manager import CaseKey, PoolManager, PoolRecord


class FakePool:
    def __init__(self) -> None:
        self.close_calls = 0
        self.close_error: Exception | None = None

    def close(self) -> None:
        self.close_calls += 1
        if self.close_error is not None:
            raise self.close_error


class InterruptedLock:
    def __init__(self, error_type: type[BaseException]) -> None:
        self.error_type = error_type
        self.release_calls = 0

    def acquire(self) -> None:
        raise self.error_type("execution wait interrupted")

    def release(self) -> None:
        self.release_calls += 1

    def __enter__(self) -> InterruptedLock:
        self.acquire()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.release()


def _files(tmp_path: Path, suffix: str) -> tuple[Path, Path]:
    model = tmp_path / f"model-{suffix}.json"
    registry = tmp_path / f"registry-{suffix}.json"
    model.write_text(f'{{"case":"{suffix}"}}', encoding="utf-8")
    registry.write_text(f'{{"registry":"{suffix}"}}', encoding="utf-8")
    return model, registry


def _record(kwargs: dict[str, Any], pool: FakePool) -> PoolRecord:
    return PoolRecord(
        key=CaseKey(
            backend=str(kwargs["backend_name"]),
            runtime_identity_hash="mock-runtime",
            model_digest=str(kwargs["model_digest"]),
            registry_digest=str(kwargs["registry_digest"]),
            compatibility_profile=str(kwargs["compatibility_profile"]),
        ),
        pool=pool,  # type: ignore[arg-type]
        workers=int(kwargs["workers"]),
        lookup_key=kwargs["lookup_key"],
    )


def _acquire(manager: PoolManager, files: tuple[Path, Path]) -> Any:
    return manager.acquire(
        backend_name="mock",
        model_path=files[0],
        registry_path=files[1],
        workers=1,
        visible=False,
    )


@pytest.mark.parametrize("reused", [False, True])
@pytest.mark.parametrize("error_type", [InterruptedError, KeyboardInterrupt])
def test_interrupted_execution_wait_releases_only_its_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reused: bool,
    error_type: type[BaseException],
) -> None:
    files = _files(tmp_path, "interrupted")
    manager = PoolManager(cache_path=tmp_path / "cache.sqlite3", license_slots=1)
    pool = FakePool()
    lock = InterruptedLock(error_type)
    records: list[PoolRecord] = []

    def create(**kwargs: Any) -> PoolRecord:
        record = _record(kwargs, pool)
        if not reused:
            record.execution_lock = lock  # type: ignore[assignment]
        records.append(record)
        return record

    monkeypatch.setattr(manager, "_new_record", create)
    if reused:
        with _acquire(manager, files):
            pass
        records[0].execution_lock = lock  # type: ignore[assignment]

    with pytest.raises(error_type, match="execution wait interrupted"), _acquire(manager, files):
        pytest.fail("interrupted acquisition must not yield the pool")

    assert lock.release_calls == 0, "a failed wait must not release another caller's lock"
    assert records[0].leases == 0, "interrupted wait leaked a resident pool lease"
    assert manager.stats()["resident_workers"] == 1
    manager.close()
    assert pool.close_calls == 1


@pytest.mark.parametrize("error_type", [RuntimeError, OSError])
def test_failed_eviction_keeps_resident_workers_charged_until_cleanup_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    first_files = _files(tmp_path, "first")
    second_files = _files(tmp_path, "second")
    manager = PoolManager(
        cache_path=tmp_path / "cache.sqlite3", license_slots=1, max_resident_cases=1
    )
    pools: list[FakePool] = []

    def create(**kwargs: Any) -> PoolRecord:
        pool = FakePool()
        pools.append(pool)
        return _record(kwargs, pool)

    monkeypatch.setattr(manager, "_new_record", create)
    with _acquire(manager, first_files):
        pass
    first_record = next(iter(manager._records.values()))
    pools[0].close_error = error_type("cleanup not confirmed")

    with pytest.raises(error_type, match="cleanup not confirmed"), _acquire(manager, second_files):
        pytest.fail("failed eviction must not admit another case")

    assert manager.stats()["resident_workers"] == 1
    assert manager.stats()["resident_cases"] == 1
    assert manager.stats()["evicted_pools"] == 0
    assert manager._records[first_record.lookup_key] is first_record
    assert len(pools) == 1
    pools[0].close_error = None
    with _acquire(manager, second_files):
        pass
    assert pools[0].close_calls == 2
    assert manager.stats()["evicted_pools"] == 1
    assert manager.stats()["resident_workers"] == 1
    manager.close()
    assert pools[1].close_calls == 1
