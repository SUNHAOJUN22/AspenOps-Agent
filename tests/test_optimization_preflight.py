from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path
from typing import Any

import pytest
from test_optimization import document

from aspenops_nexus import cli, optimization
from aspenops_nexus.batch import run_batch_document
from aspenops_nexus.config import Settings
from aspenops_nexus.mcp_server import AspenOpsTools
from aspenops_nexus.optimization import OptimizationProblem
from aspenops_nexus.optimizer import Candidate, DifferentialEvolutionResult
from aspenops_nexus.policy import PolicyError
from aspenops_nexus.scheduler import BackgroundScheduler


def _cli_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: dict[str, Any]
) -> Namespace:
    source = tmp_path / "request.json"
    source.write_text(json.dumps(request), encoding="utf-8")
    settings = Settings(state_dir=tmp_path)
    monkeypatch.setattr(cli.Settings, "from_env", classmethod(lambda cls: settings))
    return Namespace(request=str(source), output=str(tmp_path / "out.json"))


@pytest.mark.parametrize("bad_budget", [[], "4", False, None, {"max_evaluation": 8}])
def test_invalid_budget_does_not_silently_schedule_default_work(bad_budget: Any) -> None:
    request = document()
    request["optimization"]["budget"] = bad_budget
    with pytest.raises(ValueError, match="budget"):
        OptimizationProblem.from_document(request)


@pytest.mark.parametrize("target", ["model_path", "registry_path", "jobs.sqlite3", "cache.sqlite3"])
def test_checkpoint_never_replaces_source_or_durable_state(tmp_path: Path, target: str) -> None:
    request = document()
    destination = tmp_path / target
    if target.endswith("_path"):
        request[target] = str(destination)
    request["optimization"]["checkpoint_path"] = destination.name
    with pytest.raises(PolicyError, match="alias"):
        OptimizationProblem.from_document(request).checkpoint_for(Settings(state_dir=tmp_path))


@pytest.mark.parametrize("command", ["dry_run", "submit", "optimize"])
def test_cli_rejects_checkpoint_overwriting_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    request = document()
    request["optimization"]["checkpoint_path"] = "request.json"
    args = _cli_request(tmp_path, monkeypatch, request)
    monkeypatch.setattr(cli, "PoolManager", lambda **kwargs: pytest.fail("started pool"))
    with pytest.raises(PolicyError, match="alias"):
        getattr(cli, f"command_{command}")(args)
    assert not (tmp_path / "jobs.sqlite3").exists()


def test_cli_rejects_checkpoint_colliding_with_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = document()
    request["optimization"]["checkpoint_path"] = "out.json"
    args = _cli_request(tmp_path, monkeypatch, request)
    monkeypatch.setattr(cli, "PoolManager", lambda **kwargs: pytest.fail("started pool"))
    with pytest.raises(PolicyError, match="alias"):
        cli.command_optimize(args)


def test_dry_run_reports_budget_in_full_generations_and_io_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = document()
    request["optimization"]["budget"].update(generations=10, max_evaluations=11)
    args = _cli_request(tmp_path, monkeypatch, request)
    assert cli.command_dry_run(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["evaluations"] == 8
    assert report["generations"] == 1
    assert report["writes"] == 40
    assert report["semantic_operations"] == 64
    assert report["operations_per_batch"] == 32
    assert not (tmp_path / "cache.sqlite3").exists()


@pytest.mark.parametrize(
    ("issue", "message"),
    [
        ("bound", "upper bound"),
        ("choice", "lower bound"),
        ("identifier", "identifiers"),
        ("objective", "reads"),
        ("dimension", "unit"),
        ("population", "points"),
        ("io", "semantic operations"),
        ("stages", "integer"),
    ],
)
def test_mcp_preflight_and_durable_submission_reject_invalid_search_domain(
    tmp_path: Path, issue: str, message: str
) -> None:
    request = document()
    variables = request["optimization"]["variables"]
    objectives = request["optimization"]["objectives"]
    limits: dict[str, int] = {}
    if issue == "bound":
        variables[0]["upper"] = 501
    elif issue == "choice":
        variables[1]["choices"][1] = -1
    elif issue == "identifier":
        variables[0]["identifiers"] = []
    elif issue == "objective":
        objectives[0]["output_key"] = "missing"
    elif issue == "dimension":
        objectives[0].update(unit="bar", dimension="pressure")
    elif issue == "population":
        limits["max_batch_points"] = 3
    elif issue == "io":
        limits["max_semantic_operations"] = 31
    elif issue == "stages":
        request["base_writes"].pop()
        variables[0].update(key="block.input.stages", identifiers={"block": "COL1"}, unit="1")
    settings = Settings(state_dir=tmp_path, **limits)
    scheduler = BackgroundScheduler(settings)
    try:
        tools = AspenOpsTools(settings, scheduler)
        for validate in (tools.dry_run_request, tools.submit_optimization):
            with pytest.raises(ValueError, match=message):
                validate(request)
    finally:
        scheduler.stop()


def test_cli_persists_absolute_checkpoint_in_state_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = document()
    request["optimization"]["checkpoint_path"] = "snapshots/latest.json"
    args = _cli_request(tmp_path, monkeypatch, request)
    assert cli.command_submit(args) == 0
    store = cli.JobStore(tmp_path / "jobs.sqlite3")
    claimed = store.claim_next("worker", lease_s=30)
    assert claimed is not None
    assert claimed[1]["optimization"]["checkpoint_path"] == str(tmp_path / "snapshots/latest.json")


def test_plain_batch_does_not_silently_strip_optimization(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="optimization"):
        run_batch_document(document(), Settings(state_dir=tmp_path))


def test_repeated_infeasible_vector_keeps_selected_score_and_source_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = document()
    request["optimization"]["objectives"] = [{"output_key": "duty"}]
    vector = (80.0, 1.0)

    def search(evaluate: Any, *args: Any, **kwargs: Any) -> DifferentialEvolutionResult:
        scores = evaluate([vector, vector])
        selected = Candidate(vector, *scores[1])
        return DifferentialEvolutionResult(selected, (selected,), 2, 0)

    def batch(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {"ok": False, "values": {"duty": duty}, "request_hash": key}
            for duty, key in [(10, "first"), (25, "second")]
        ]

    monkeypatch.setattr(optimization, "differential_evolution_batch", search)
    monkeypatch.setattr(optimization, "run_batch_document", batch)
    result = optimization.run_optimization_document(request, Settings(state_dir=tmp_path))
    best = result["best"]
    assert best["objectives"] == [best["scalar_objective"]] == [25.0]
    assert best["request_hash"] == "second"
    assert result["feasible_evaluations"] == 0
    assert all(not item["feasible"] for item in result["pareto"])
