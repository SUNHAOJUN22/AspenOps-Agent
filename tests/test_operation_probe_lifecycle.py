from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from aspenops_nexus.cache import ResultCache

ROOT = Path(__file__).resolve().parents[1]


def _probe_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "cache_lifecycle_operation_probe", ROOT / "scripts/measure_operation_counts.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("probe_name", ["pool_counts", "cache_counts", "memory_cache_counts"])
@pytest.mark.parametrize("fail_after_read", [False, True])
def test_operation_probe_closes_owned_cache_before_return_or_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, probe_name: str, fail_after_read: bool
) -> None:
    probe = _probe_module()
    caches: list[ResultCache] = []
    original_init = ResultCache.__init__
    original_read = ResultCache.get_many

    def remember_cache(cache: ResultCache, path: str | Path) -> None:
        original_init(cache, path)
        # Retain the instance: GC must not substitute for the owner's close.
        caches.append(cache)

    def failed_read(cache: ResultCache, keys: list[str]) -> dict[str, dict[str, Any]]:
        original_read(cache, keys)
        raise RuntimeError("injected operation-probe failure after opening SQLite")

    monkeypatch.setattr(ResultCache, "__init__", remember_cache)
    if fail_after_read:
        monkeypatch.setattr(ResultCache, "get_many", failed_read)
    try:
        if fail_after_read:
            with pytest.raises(RuntimeError, match="injected operation-probe failure"):
                getattr(probe, probe_name)(tmp_path)
        else:
            assert isinstance(getattr(probe, probe_name)(tmp_path), dict)
        assert len(caches) == 1
        assert caches[0]._reader is None
        assert not caches[0]._pending_hits
        # This also exercises the actual Windows file-lock contract in CI.
        caches[0].path.unlink()
    finally:
        for cache in caches:
            cache.close()
