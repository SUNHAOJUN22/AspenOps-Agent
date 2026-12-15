# AspenOps 2.0

**Run batches on existing Aspen Plus and Aspen HYSYS models and see which operating points meet your criteria.**

[中文](README.md) · [Quick start](#quick-start) · [Optimization](#constrained-optimization) · [Connect a model](#operational-workflows-and-configuration) · [Agent workflow](#concise-technical-route) · [Validation](#delivery-acceptance) · [Implementation guide](docs/implementation-guide.en.md)

![version-2.0.0-delivery](https://img.shields.io/badge/version-2.0.0-111827)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11--3.13-3776AB)
![Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-0F766E)

A flowsheet can converge while product purity misses its target or a material balance exceeds tolerance. AspenOps records variables, units, bounds and acceptance criteria in one request. Each operating point retains its readings, acceptance decision and reasons for failure.

| Task | Start here | Result |
|---|---|---|
| Compare feed temperatures and reflux ratios | [Three-point sweep](examples/guarded-mock-batch.example.json) | Purity, reboiler duty, constraint checks and an evidence bundle |
| Optimize duty subject to a purity constraint | [Mixed-variable optimization](examples/optimization-request.example.json) | Evaluation budget, feasible count, weighted best candidate and Pareto archive |
| Submit long jobs from an agent | [MCP guide](docs/agent-usage.md) | Job IDs, progress, cancellation and verifiable results |

**Supported use.** The built-in Mock examples in `aspenops-nexus 2.0.0` run on Linux and Windows without an Aspen license. Real solves require Windows, an Aspen license and a reviewed model. Mock regressions do not qualify real Aspen.

## Quick start

With Git, uv and Python 3.12 available, run the following commands in a new directory. uv creates an environment from the lockfile.

```bash
git clone https://github.com/SUNHAOJUN22/AspenOps-Agent.git
cd AspenOps-Agent
uv run --frozen aspenops demo
```

Expect version `2.0.0` and three entries in `results`, each with `ok=true` under the default settings. The next example shows how changing a specification affects acceptance.

### Screen operating points by product purity

```bash
uv run aspenops dry-run examples/guarded-mock-batch.example.json
uv run aspenops run-batch examples/guarded-mock-batch.example.json --output var/guarded-results.json --bundle var/guarded-run-bundle.zip
uv run aspenops verify-bundle var/guarded-run-bundle.zip
```

Preflight reports 3 evaluations, 15 writes and 18 declared reads. The example requests two workers. The default license limit allows one. The table shows output from the [Mock model](src/aspenops_nexus/backends/mock.py), including a second run with a tighter purity specification.

| Feed temperature (°C) | Reflux ratio | Product purity | Reboiler duty (kW) | Purity ≥ 85% | Purity ≥ 89% |
|---:|---:|---:|---:|:---:|:---:|
| 70 | 1.8 | 87.24% | 215.04 | Pass | Fail |
| 90 | 2.4 | 88.32% | 264.00 | Pass | Fail |
| 110 | 3.0 | 89.40% | 312.96 | Pass | Pass |

**All three points converged. Only the third reached 89% purity.** To reproduce the last column, copy the [request](examples/guarded-mock-batch.example.json), change `constraints[0].value` from `0.85` to `0.89` and rerun the commands with the copy. The first two points report `constraint_failed:minimum_product_purity`. The batch exits with code `2` and preserves diagnostics in `var/guarded-results.json`.

The `unsigned-valid` verification status confirms that bundle contents match their digests. The `declared_feed_setpoint` check compares the feed readback with its 120 kg/h setpoint. A complete mass balance also requires all outlet flows. [Example regression](tests/test_readme_guarded_example.py)

### Constrained optimization

The [optimization example](examples/optimization-request.example.json) varies feed temperature continuously and selects reflux from a discrete list. It sets a separate 82% purity floor and trades off duty and purity using a dimensionless weighted objective.

```bash
uv run aspenops dry-run examples/optimization-request.example.json
uv run aspenops optimize examples/optimization-request.example.json --output var/optimization-result.json
```

An initial population of four and one trial generation require eight evaluations and 64 semantic operations. With seed `7`, all eight Mock candidates were feasible. The selected point had a temperature of 79.43 °C, reflux ratio of 1.5, purity of 85.50% and duty of 210.86 kW. Use these numbers to check the example.

Read `feasible_evaluations` before using `best.feasible`, `best.decoded` or `pareto`. If no point is feasible, use the least-violating candidates for diagnosis only. Each `request_hash` links a candidate to its evaluation record. [Optimizer guide](docs/optimization-engine.md)

## Delivery acceptance

| Scope | Verified outcome |
|---|---|
| [Source baseline `28a1e66`](https://github.com/SUNHAOJUN22/AspenOps-Agent/commit/28a1e66ea20eb5793f1aa85ea6e6a1b711737578) | The same source tree passed 2,332 tests on Linux with Python 3.12, with no skips and 95.42% total coverage including branches. Reverse and seeded-random runs also passed. |
| Continuous integration | [Linux quality and test matrix](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions/runs/49437594061) and [Windows control-plane checks](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions/runs/49437594221) passed. |
| Installed package | The installed wheel and source checkout produced identical SHA-256 digests for the optimization result JSON. An MCP stdio job also wrote its checkpoint and passed unsigned bundle verification. |
| Formal delivery and engineering approval | This baseline does not include `docs/DELIVERY_QUALIFICATION.json`. Licensed Aspen Plus / HYSYS acceptance remains **`PENDING_REAL_ASPEN_CERTIFICATION`**. |

The [quality report](docs/quality-report.md) records an archived validated baseline. Its evidence is not an automatic claim about later commits. For a different revision, check its [workflow runs](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions) and [acceptance checklist](README_ACCEPTANCE.md).

## Execution architecture

![AI schematic of request validation, process isolation, point acceptance and evidence collection](docs/assets/ai-generated/architecture.png)

The [registry](src/aspenops_nexus/registry.py) binds variables to verified nodes. The [execution plan](src/aspenops_nexus/evaluation_plan.py) checks units, permissions and duplicate writes. The [worker pool](src/aspenops_nexus/pool.py) operates on private model copies. The [scheduler](src/aspenops_nexus/scheduler.py) handles queues and retries. The [evaluator](src/aspenops_nexus/evaluation.py) checks each point. The simulator and user model supply thermodynamics, equipment equations and flowsheet solutions.

## Operational workflows and configuration

### Connect an existing model

1. Follow the [Windows setup guide](docs/windows-setup.md). Include `--extra windows` when syncing dependencies for a real backend. Run `uv run aspenops doctor --probe` to check registered interfaces. Discovery of a ProgID confirms registration only.
2. Use the [environment template](.env.example) to set process variables. Verify each model's [registry](examples/node-registry.example.json) paths, identifiers, units and bounds.
3. Run a reference point and check readings, convergence and complete balances against reviewed values. Determine concurrency from license capacity, memory usage and stability.

| Setting | Default | Purpose |
|---|---|---|
| `ASPENOPS_BACKEND` / `ASPENOPS_MODE` | `mock` / `default` | Choose `aspen_plus` or `hysys` for real execution. `readonly` prohibits writes. |
| `ASPENOPS_ALLOWED_ROOTS` / `ASPENOPS_STATE_DIR` | empty / `var` | Real backends require absolute roots and an absolute state directory within an allowed root. |
| `ASPENOPS_LICENSE_SLOTS` / `ASPENOPS_MAX_WORKERS` | `1` / license slots | Declared license capacity and worker limit. |
| `timeout_s` / `ASPENOPS_STARTUP_TIMEOUT_S` | 1200 / 90 seconds | Per-point response and worker startup limits. |

[All settings](src/aspenops_nexus/config.py) · [HYSYS convergence](docs/hysys-convergence-contracts.md) · [Licensed validation](docs/real-aspen-certification.md)

### Queue a long job

Use the same state directory in both terminals. Start the scheduler in terminal A.

```bash
uv run aspenops scheduler
```

In terminal B, submit a request and check its status. The following commands use Bash. In PowerShell, use `ConvertFrom-Json` to read `.job_id`.

```bash
JOB_ID=$(uv run aspenops submit examples/guarded-mock-batch.example.json | python -c "import json,sys; print(json.load(sys.stdin)['job_id'])")
uv run aspenops job "$JOB_ID"
# Run only to cancel the job
uv run aspenops cancel "$JOB_ID" --grace-s 2
```

[Durable requests](src/aspenops_nexus/durable_request.py) pin model, registry and checkpoint paths and record `paths_pinned` and `submission_cwd`. Recoverable failures enter `retry_wait`. Exhausting retries moves the job to `dead_letter`.

## Concise technical route

For MCP, install the `agent` extra (`mcp>=1.30.0,<2`). Start the local stdio server from a separate terminal or through your client.

```bash
uv sync --frozen --extra agent
uv run aspenops mcp
```

1. Call `system_info` and record the backend and ProgID.
2. Use `list_semantic_variables` to check the current model's registered inputs and outputs.
3. Run `dry_run_request` after each change to the batch definition. Check bounds, required outputs and budgets.
4. For long solves or more than 16 points, use `submit_batch`. Poll `job_status` and retrieve `job_result`. Small synchronous jobs can use `run_batch_sync`.
5. Require `ok=true` for each accepted point. A job marked `completed` has finished scheduling.
6. Preserve the results and run `verify_evidence_bundle` before reporting them.

Optimizations use `submit_optimization`, `optimization_status`, `optimization_result` and `cancel_optimization`. [MCP tools](src/aspenops_nexus/mcp_server.py) · [Server lifecycle](docs/assets/readme/mcp-runtime-lifecycle.svg)

<details>
<summary>Execution sequence, concurrency limit and point acceptance formula</summary>

![AI schematic of environment discovery, variable binding, job submission and bundle verification](docs/assets/ai-generated/roadmap.png)

$$
W_{\rm eff}=\min(W_{\rm request},W_{\max},L_{\rm declared}),\qquad
\mathrm{ok}=C_{\rm comm}\land C_{\rm engine}\land C_{\rm conv}\land C_{\rm finite}\land C_{\rm constraint}\land C_{\rm balance}.
$$

The administrator sets the license capacity $L_{\rm declared}$. The minimum of the requested workers, worker limit and license capacity determines concurrency. The six terms check communication, engine success, convergence, numerical validity, constraints and balances. Only declared conditions are checked.

</details>

## Process design checks

Process intent uses `aspenops.flowsheet/v1`. DWSIM, IDAES and Modelica/FMI execution remain `planned`. No adapter for those backends or generic IR compiler is available. The v2 example returns `PLAN_ONLY`. A validated design still requires modeling and solving in the target simulator. [IR guide](docs/process-intent-ir.md) · [Adapter requirements](docs/native-adapter-conformance.md)

<details>
<summary>Generate validation reports and the dashboard</summary>

```bash
uv run python scripts/validate_process_ir.py examples/process-intent.example.json \
  --canonical-output var/ci/process-intent-canonical.json \
  --report-output var/ci/process-intent-report.json
uv run python scripts/render_process_ir_dashboard.py \
  --input var/ci/process-intent-report.json \
  --output-html var/ci/process-ir-dashboard.html \
  --output-svg var/ci/process-ir-dashboard.svg
uv run python scripts/validate_process_design_v2.py \
  examples/process-requirement-v1.example.json examples/process-design-v2.example.json \
  --report-output var/ci/process-design-report.json
```

v1 checks components, equipment, ports, streams, references and resource limits. Canonical ordering fixes graph identity. v2 adds requirement binding, parameters, composition, charge, mass and recycle contracts. `process-ir-dashboard.html` shows contract checks, not external simulation results. Native builds require manifest, schema, unit, transaction, failure-isolation, topology-readback, signed qualification and revocation checks. Missing evidence blocks execution. [Governed builder](src/aspenops_nexus/native_builder.py)

</details>

## Native failure isolation

<details>
<summary>Worker, cache and warm-start recovery rules</summary>

Worker IPC binds protocol version, request ID and result schema. Real backends require Windows Job Object supervision. Termination checks PID, creation time, executable fingerprint and descendant ownership. It must not terminate independently launched user Aspen processes. New handles become cleanup-owned before identity validation, and interrupted startup/replacement cleans acquired workers. [Startup ownership regressions](tests/test_pool_startup_ownership.py) · [Process supervision](src/aspenops_nexus/windows_job.py)

`timeout_s` budgets one worker response, not queueing, startup, rebuilding and evidence packaging combined. A timeout returns `worker_timeout` and recycles its worker. Point/age thresholds, crashes, protocol mismatch and taint have independent recycling paths. Replacement increments generation without restoring old live state. [Worker implementation](src/aspenops_nexus/worker.py)

### Cache and live state

Independent `reinitialize` points support persistent caching, `same_batch_dedup` and `inflight_singleflight`. SQLite WAL and an in-memory LRU reduce repeated reads. Deep copies isolate caller changes. Failure caching is off by default. `ASPENOPS_CACHE_FAILURES` still excludes communication/engine failures and tainted workers. Canonical JSON uses `allow_nan=False`. [Cache implementation](src/aspenops_nexus/cache.py)

**A cache hit is an independent historical result**. It does not write state into the current worker. `warm_start` disables caching and requires one worker, the same session and strictly increasing unique steps. It cannot mix with cold points. Binding persists across calls and leases. Dispatched steps consume their number even without convergence. Cancellation before dispatch does not. `warm_start_session_mismatch` and `warm_start_step_not_increasing` reject before reads/writes while preserving the original trajectory. Session labels are not user authentication.

Shutdown, replacement, timeout or failed cold initialization invalidate continuation. After `warm_start_state_lost`, only an **actual** `reinitialize` in the current worker with communication success, engine success and convergence clears the old binding. A cached cold result cannot restore live state. Constraint acceptance remains separate. [Warm-start contracts](tests/test_warm_start_session_binding.py)

</details>

## Mathematical and engineering contracts

<details>
<summary>Units, balance tolerances, objective scaling and evaluation budget</summary>

![AI-generated algorithm schematic: dimensional observations, dimensionless objectives, bounded DE and per-point balances](docs/assets/ai-generated/algorithm.png)

**Optimizer overview (AI-generated).** The optimizer proposes candidates for validation. Finishing a search does not grant engineering feasibility. The implementation formulas below define the precise quantities, units and error semantics used to interpret the image.

### Numerical admission and units

Requests reject duplicate JSON keys, nonfinite numbers and nonzero decimals that underflow to zero during parsing. The optimizer additionally rejects booleans, numeric strings, overflow and nonzero Decimal/Fraction underflow. A floating-point value already rounded to zero by its caller cannot reveal its original value. [Request parser](src/aspenops_nexus/json_input.py) · [Optimizer boundary regressions](tests/test_optimizer_numeric_inputs.py)

$$
y=\frac{a_sx+b_s-b_t}{a_t}.
$$

$x,y$ are values in source and target units. $a$ gives the scale and $b$ the offset to a shared base unit. Conversion applies only to supported compatible dimensions. An absolute $20\,{}^\circ\mathrm C$ becomes $293.15\,\mathrm K$. A $10\,{}^\circ\mathrm C$ temperature difference is $10\,\mathrm K$. Objective scales must not acquire an absolute-temperature offset. [units.py](src/aspenops_nexus/units.py)

### Balance residuals and tolerances

Readback quantities $q_i$ are converted to a shared `base_unit`. $c_i$ are finite dimensionless coefficients, $b$ is the declared target and $f$ is the scale floor.

$$
r=\operatorname{fsum}(c_1q_1,\ldots,c_nq_n,-b),\quad
S=\max\left(\sum_i|c_iq_i|,f\right),\quad \rho=|r|/S,
$$

$$
\mathrm{passed}=\mathrm{valid}\land\left(|r|\le a_{\rm tol}\ \lor\ \rho\le r_{\rm tol}\right).
$$

$r,S,f,a_{\rm tol}$ share one unit. $\rho,r_{\rm tol}$ are dimensionless. $S$ must be positive and excludes $|b|$. `valid` checks finiteness, domains and underflow before tolerances: nonzero product underflow fails, while nonzero ratio underflow uses a conservative positive upper bound tagged `relative_upper_bound`. `constraint_non_finite` / `balance_non_finite` indicate invalid evidence. `constraint_failed` / `balance_failed` indicate failed declared checks. Other scalar constraints retain their own operators and tolerances. [evaluation.py](src/aspenops_nexus/evaluation.py)

### Dimensionless objectives and a finite search budget

$$
z_j=\sigma_j\frac{y_j-r_j}{s_j},\quad J=\sum_jw_jz_j,\quad s_j>0,\ w_j>0.
$$

$y_j,r_j,s_j$ are the objective value, reference and positive scale in compatible units. $\sigma_j=+1$ minimizes and $-1$ maximizes. $z_j,J,w_j$ are dimensionless. Feasible candidates outrank infeasible ones. Feasible candidates compare objectives. Infeasible candidates compare a diagnostic violation score, which is not a physical engineering loss in a common unit.

DE/rand/1/bin uses $v_d=a_d+F_m(b_d-c_d)$ within declared bounds. $a_d,b_d,c_d$ share the units of $x_d\in[\ell_d,h_d]$. $F_m$ is dimensionless. In normal, uncancelled execution, population $P\ge4$, budget $B\ge P$ and requested generations $G\ge0$ give

$$
G_*=\min\left(G,\left\lfloor\frac{B-P}{P}\right\rfloor\right),\qquad
N_{\rm eval}=P(1+G_*)\le B.
$$

A remaining budget smaller than a complete generation does not start that generation. $P,B,G,N_{\rm eval}$ are integer counts. Caching can reduce actual solves, so candidate evaluations are not real-engine run counts. The algorithm does not guarantee a global optimum. Its population is not a thermodynamic ensemble. [optimizer.py](src/aspenops_nexus/optimizer.py) · [Optimization guide](docs/optimization-engine.md)

</details>

## Statistical-mechanics context and the seven-repository route

<details>
<summary>Related projects, canonical ensembles and species balances</summary>

![AI-generated seven-repository route: independent repositories, proposed handoffs and physical context equations](docs/assets/ai-generated/seven-repo-roadmap.png)

**Related projects (AI-generated).** The seven repositories remain independent. Dashed connections are proposed interfaces, not an implemented end-to-end runtime. Statistical-mechanics, rate and uncertainty formulas in the image provide scientific context. AspenOps has no partition-function, rate-constant or covariance-propagation solver.

For a canonical equilibrium system at fixed $N,V,T$ with $T>0$, microstate energies $E_i$ define

$$
\beta=(k_BT)^{-1},\quad Z=\sum_i e^{-\beta E_i},\quad
p_i=Z^{-1}e^{-\beta E_i},\quad
F=-k_BT\ln Z=U-TS,\quad S=-k_B\sum_i p_i\ln p_i.
$$

$k_B$ is Boltzmann's constant. $E_i,U,F$ are in joules, $T$ in kelvin and $S$ in joules per kelvin. $p_i,Z$ are dimensionless and $U=\sum_i p_iE_i$. These are microscopic-system energies, not molar energies. A molar expression uses $R$. Entropy is a physical statistical quantity, not agent confidence or a candidate-search score. [Tong: canonical ensemble and free energy](https://www.damtp.cam.ac.uk/user/tong/statphys/statmechhtml/S1.html)

An open reacting unit has the general species-accumulation relation

$$
\frac{dn_i}{dt}=\dot n_{i,\rm in}-\dot n_{i,\rm out}+V\sum_a\nu_{ia}r_a.
$$

$n_i$ is species amount in moles, $\dot n_i$ is mol/s, $V$ is m³, $r_a$ is the uniform or volume-averaged reaction rate in mol/(m³·s), and $\nu_{ia}$ is a dimensionless stoichiometric coefficient. Steady state sets the left side to zero. Total molar flow need not be conserved in a reacting system. This is model-review context. The software checks only declared observable linear terms. Actual mass and energy conservation require complete stream and transfer terms.

See [exact prompts and byte provenance](docs/assets/ai-generated/README.md) for all four images. Twenty-three earlier engineering SVGs remain in the [historical gallery](docs/assets/README.md). The [earlier English hero](docs/assets/readme-vnext/hero.en.svg) is an ordinary historical link. Every current explanatory figure uses the native AI PNGs above.

</details>

## Improvement priorities and practical limits

<details>
<summary>Search bounds, worker capacity and performance measurement</summary>

Establish credible results before increasing throughput. Use the evidence in the table to assess each change.

| Priority | Action | Evidence required |
|---|---|---|
| 1. Model and physical boundaries | Complete the real registry, Golden Cases, mass/energy terms and engineering tolerances | Licensed Windows runs, raw point results and engineer acceptance |
| 2. Effective search domain | Establish a feasible region with a few cold points. Fix references and unit scales before expanding LHS/DE | Feasible fraction, failure classes, budget and candidate trace |
| 3. Avoid repeated work | Cache/deduplicate independent cold points. Omit unused outputs and registry reads | Identity consistency, operation counts and numerical equivalence |
| 4. Evidence-based concurrency | Start with one worker and scale against actual licenses, memory and stability | Same-environment measurements and complete failures. Mock timings are not Aspen speedups |
| 5. Additional solvers | Implement and execute conformance contracts for each planned adapter | Manifest, units, transactions, failure isolation and target-version witnesses |

```bash
uv run aspenops benchmark --points 4 --workers 1,2
uv run python scripts/measure_cli_startup.py --output var/ci/cli-startup.json
uv run python scripts/measure_operation_counts.py --output var/ci/operation-counts.json
uv run python scripts/measure_job_store_queries.py --output var/ci/job-store-query-plan.json
```

Interpret `cli-startup.json`, `operation-counts.json` and `job-store-query-plan.json` alongside repeated same-environment, same-workload measurements. [Performance Audit V2](docs/performance-audit-2026-07-27-v2.md) is a historical comparator. New improvement claims require new measurements. This code does not grant plant safety, property-model applicability or industrial certification.

</details>

## Development and troubleshooting

Runtime implementation lives in `src/aspenops_nexus/`, requests in `examples/`, behavior regressions in `tests/`, and audits/packaging/measurements in `scripts/`. [CONTRIBUTING](CONTRIBUTING.md) defines the complete development gates.

| Symptom | First checks |
|---|---|
| Preflight rejection | Allowed paths, registry permissions, units, bounds, budgets and required outputs |
| `worker_timeout` | Response budget, solver state and recycling evidence. Termination is not convergence |
| Warm-start rejection | Active session, last dispatched step and actual cold initialization of the current worker |
| `balance_underflow` or nonfinite evidence | Raw numbers, scale, missing terms and derived overflow. Never turn a nonzero value into zero |
| Persistent pending job | Running scheduler and shared state directory |
| Evidence/license failure | Target SHA, trust root, validity period, revocation state and original blocking logs |

[Apache-2.0](LICENSE) covers this repository's code. Aspen Plus, Aspen HYSYS, Windows, customer models and commercial process data retain their own licensing and usage requirements.

## Reproduce software checks

The repository maintains one long-lived branch, `main`. To reproduce the checks, use the CI toolchain with uv 0.11.16 and Python 3.12. Keep the test, build and signature records with their source commit.

<details>
<summary>Local tests, build and GitHub Actions evidence</summary>

```bash
uv lock --check
uv sync --frozen --extra dev --extra agent --extra signing
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run python -m compileall -q src scripts
uv run python scripts/audit_source_tree.py
uv run pytest -W error::ResourceWarning \
  --cov=aspenops_nexus --cov-branch --cov-fail-under=95.0
uv build
uv run python scripts/check_mcp.py
uv run python scripts/check_wheel_metadata.py --dist-dir dist
uv run python scripts/validate_process_ir.py examples/process-intent.example.json
uv run aspenops --version
uv run aspenops demo
uv run python scripts/verify_delivery.py --root . --output var/ci/delivery-acceptance.json
```

CI audits six frozen dependency combinations across Linux and Windows with Python 3.11, 3.12 and 3.13. It also runs Bandit `1.9.4` high/high and Python 3.12 reverse/fixed-random order tests. `ci.yml` uses `ubuntu-24.04`. `windows-control-plane.yml` uses `windows-2025`. `generate-performance-evidence.yml` and `licensed-aspen-certification.yml` cover their respective evidence paths. Workflow files define the actual execution matrix.

Manual workflows check `refs/heads/main` before `actions/checkout`. A non-main dispatch fails explicitly with exit code 2. Candidate/baseline comparisons use `detached` worktrees. Licensed jobs run serially on protected self-hosted Windows, require `expected_head_sha == GITHUB_SHA` and record `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT`, `LICENSED_EVIDENCE_DIR`, `run-metadata.txt` and `job_status`. Evidence uses `RUNNER_TEMP` / `${{ runner.temp }}`. Artifact names include `github.run_id` / `github.run_attempt`. Licensed upload uses `aspenops-licensed-artifact` with `if-no-files-found: error`. [Licensed control plane](docs/licensed-certification-control-plane.md)

Read software, Windows-control-plane and licensed-evidence dashboards separately. Real-engine Golden Cases, signed evidence and engineer acceptance are all required. A long stability run must record actual active time and cycle results. One regression run does not prove six hours completed. [Acceptance checklist](README_ACCEPTANCE.md) · [Complete delivery process](docs/delivery-acceptance.md)

The [dashboard generator](scripts/render_test_dashboard.py) reads the supplied run's JUnit and coverage artifacts to produce `test-dashboard-quality.html`, `test-dashboard-windows.html` and `test-dashboard-licensed.html` for their respective jobs. Each dashboard summarizes only the supplied evidence and preserves missing, skipped or failed checks.

</details>

## Deterministic delivery bundle

<details>
<summary>Create a reproducible source package, SBOM and digests</summary>

Run bundles bind request, results, model/registry and environment digests. Readers reject unsafe paths, duplicate declarations, oversized members and digest mismatches. SHA-256 establishes the identity of declared bytes. Ed25519 requires an externally trusted public key. An embedded key cannot appoint itself as a trust root. [Evidence implementation](src/aspenops_nexus/provenance.py)

`scripts/build_delivery_bundle.py` requires a clean Git tree and the actual current SHA. It emits `aspenops-source-<sha12>.zip`, `aspenops-handover-<sha12>.zip`, `aspenops-sbom-<sha12>.spdx.json` (`SPDX-2.3`) and `SHA256SUMS`, using sorted members and canonical timestamps.

```bash
# Run on committed, verified, clean main
uv run python scripts/build_delivery_bundle.py \
  --root . --output-dir var/delivery --source-sha "$(git rev-parse HEAD)"
uv run python scripts/verify_delivery.py \
  --root . --require-current-qualification \
  --output var/ci/delivery-acceptance-current.json
```

`--require-current-qualification` needs qualifying evidence for the current source. Building a ZIP alone grants no PASS. Integrity, source authenticity and engineering applicability are separate judgments. [Bundle format](docs/delivery-bundle.md)

</details>

<!-- CURRENT_MAIN_ACCEPTANCE_V2:START -->
## Regenerable implementation index

This index is generated by `scripts/refresh_current_main_readme.py --write` and checked for a fixed point with `--check`. The mathematical definitions and executable workflows above are the primary usage guide; the source files and earlier concept diagram below remain traceable references.

[`src/aspenops_nexus/process_ir.py`](src/aspenops_nexus/process_ir.py) · [`src/aspenops_nexus/models.py`](src/aspenops_nexus/models.py) · [`src/aspenops_nexus/pool.py`](src/aspenops_nexus/pool.py)

[Earlier English code-contract diagram](docs/current-main/aspenops-current-main-en.svg)

Software gates are not licensed Aspen Plus/HYSYS engineering certification; the external state remains PENDING_REAL_ASPEN_CERTIFICATION.

<!-- CURRENT_MAIN_ACCEPTANCE_V2:END -->
