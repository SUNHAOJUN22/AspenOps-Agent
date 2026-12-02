from __future__ import annotations

import gc
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from aspenops_nexus.cache import ResultCache


@pytest.mark.parametrize("writer", ["instance", "process"])
@pytest.mark.parametrize("mutation", ["replace", "clear"])
def test_warm_cache_observes_committed_external_changes(
    tmp_path: Path, writer: str, mutation: str
) -> None:
    path = tmp_path / "cache.sqlite3"
    cache = ResultCache(path)
    try:
        cache.put("key", {"value": "old"})
        assert cache.get("key") == {"value": "old"}
        if writer == "instance":
            other = ResultCache(path)
            try:
                if mutation == "replace":
                    other.put("key", {"value": "new"})
                else:
                    assert other.clear() == 1
            finally:
                other.close()
        else:
            # A real separate process rules out in-process invalidation registries.
            sql = (
                'UPDATE result_cache SET payload = \'{"value":"new"}\''
                if mutation == "replace"
                else "DELETE FROM result_cache"
            )
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sqlite3, sys; "
                    "c = sqlite3.connect(sys.argv[1]); "
                    "c.execute(sys.argv[2]); c.commit(); c.close()",
                    str(path),
                    sql,
                ],
                check=True,
                timeout=30,
            )
        expected = {"value": "new"} if mutation == "replace" else None
        assert cache.get("key") == expected
    finally:
        cache.close()


@pytest.mark.parametrize("close_before_mutation", [False, True])
def test_local_write_does_not_hide_external_invalidation(
    tmp_path: Path, close_before_mutation: bool
) -> None:
    path = tmp_path / "cache.sqlite3"
    cache = ResultCache(path)
    other = ResultCache(path)
    try:
        cache.put("key", {"value": "old"})
        assert cache.get("key") == {"value": "old"}
        if close_before_mutation:
            cache.close()
        other.put("key", {"value": "new"})
        cache.put("local", {"value": 3})
        assert cache.get_many(["key", "local"]) == {
            "key": {"value": "new"},
            "local": {"value": 3},
        }
    finally:
        cache.close()
        other.close()


def test_external_corruption_cannot_be_hidden_by_a_warm_entry(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite3"
    cache = ResultCache(path)
    try:
        cache.put("key", {"value": 1})
        assert cache.get("key") == {"value": 1}
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("UPDATE result_cache SET payload = '{\"value\":NaN}'")
        assert cache.get("key") is None
        assert cache.stats() == {"entries": 0, "hits": 0}
    finally:
        cache.close()


def test_cache_observer_is_safe_across_caller_threads(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite3"
    cache = ResultCache(path)
    other = ResultCache(path)
    try:
        cache.put("key", {"value": 1})
        assert cache.get("key") == {"value": 1}
        other.put("key", {"value": 2})
        with ThreadPoolExecutor(max_workers=2) as executor:
            assert list(executor.map(cache.get, ["key"] * 8)) == [{"value": 2}] * 8
    finally:
        cache.close()
        other.close()


@pytest.mark.parametrize("explicit_close", [False, True])
def test_cache_read_connections_are_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit_close: bool
) -> None:
    connections = []
    original_connect = sqlite3.connect

    class TrackedConnection(sqlite3.Connection):
        was_closed = False

        def close(self) -> None:
            self.was_closed = True
            super().close()

    def tracked_connect(*args: Any, **kwargs: Any) -> TrackedConnection:
        connection = original_connect(*args, **kwargs, factory=TrackedConnection)
        assert isinstance(connection, TrackedConnection)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", tracked_connect)
    cache = ResultCache(tmp_path / "cache.sqlite3")
    cache.put("key", {"value": 1})
    assert cache.get("key") == {"value": 1}
    if explicit_close:
        cache.close()
        cache.close()
    else:
        del cache
        gc.collect()
    assert connections and all(connection.was_closed for connection in connections)
