# AspenOps 2.0

**批量运行 Aspen Plus 和 Aspen HYSYS 的已有模型，逐点判断哪些工况可用。**

[English](README.en.md) · [快速开始](#快速开始) · [约束优化](#约束优化) · [模型接入](#实际工作流与配置) · [Agent 调用](#简洁技术路线) · [验证记录](#交付验收) · [完整指南](docs/implementation-guide.zh-CN.md)

![version-2.0.0-delivery](https://img.shields.io/badge/version-2.0.0-111827)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11--3.13-3776AB)
![Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-0F766E)

流程模拟收敛后，产品纯度可能仍低于要求，物料衡算也可能超出容差。AspenOps 把变量、单位、边界和验收条件写进同一份请求。运行后，每个工况都有独立的判定、原始读数和失败原因，便于筛选候选工况、复核结果或继续优化。

| 你要完成的任务 | 从这里开始 | 可以得到什么 |
|---|---|---|
| 比较不同温度和回流比 | [三工况扫描](examples/guarded-mock-batch.example.json) | 各点纯度、再沸器热负荷、约束判定和结果包 |
| 在纯度约束下优化热负荷 | [混合变量优化](examples/optimization-request.example.json) | 评估预算、可行候选数、加权最优点和 Pareto 集 |
| 让 Agent 提交长任务 | [MCP 接入](docs/agent-usage.md) | 任务编号、进度、取消接口和可核验的证据包 |

**适用范围**　`aspenops-nexus 2.0.0` 可在 Linux 与 Windows 运行内置 Mock 示例，无需 Aspen 许可证。真实流程求解依赖 Windows、有效的 Aspen 授权及经过核对的模型。Mock 回归验证不代表真实 Aspen 已验收。

## 快速开始

准备 Git、uv 和 Python 3.12。在新目录中运行以下命令，uv 会按锁文件创建环境。

```bash
git clone https://github.com/SUNHAOJUN22/AspenOps-Agent.git
cd AspenOps-Agent
uv run --frozen aspenops demo
```

输出包含版本 `2.0.0` 和三个工况的 `results`。默认配置下三点均返回 `ok=true`。要看约束如何改变筛选结果，继续运行下面的示例。

### 用纯度要求筛选工况

```bash
uv run aspenops dry-run examples/guarded-mock-batch.example.json
uv run aspenops run-batch examples/guarded-mock-batch.example.json --output var/guarded-results.json --bundle var/guarded-run-bundle.zip
uv run aspenops verify-bundle var/guarded-run-bundle.zip
```

预检显示 3 次评估、15 次写入和 18 次声明读取。示例请求 2 个工作进程，默认许可槽数将并发限制为 1。下表为内置 [Mock 模型](src/aspenops_nexus/backends/mock.py) 的运行结果，最后一列来自调高纯度下限后的第二次运行。

| 进料温度 / °C | 回流比 | 产品纯度 | 再沸器热负荷 / kW | 纯度 ≥ 85% | 纯度 ≥ 89% |
|---:|---:|---:|---:|:---:|:---:|
| 70 | 1.8 | 87.24% | 215.04 | 通过 | 未通过 |
| 90 | 2.4 | 88.32% | 264.00 | 通过 | 未通过 |
| 110 | 3.0 | 89.40% | 312.96 | 通过 | 通过 |

**三个工况均收敛，只有第三个满足 89% 的纯度要求。** 复制[示例请求](examples/guarded-mock-batch.example.json)，把副本中 `constraints[0].value` 从 `0.85` 改为 `0.89`，用副本路径重复上述命令即可复现。前两点会记录 `constraint_failed:minimum_product_purity`。批次退出码为 `2`，诊断仍保存在 `var/guarded-results.json`。

`verify-bundle` 返回 `unsigned-valid` 表示包内文件与摘要一致。`declared_feed_setpoint` 仅核对进料读回值与 120 kg/h 的设定值，完整质量衡算还需要各出口流量。[示例回归测试](tests/test_readme_guarded_example.py)

### 约束优化

[优化示例](examples/optimization-request.example.json) 将进料温度作为连续变量、回流比作为离散选项。它采用独立的纯度下限 82%，按无量纲加权目标权衡热负荷与纯度。

```bash
uv run aspenops dry-run examples/optimization-request.example.json
uv run aspenops optimize examples/optimization-request.example.json --output var/optimization-result.json
```

种群大小为 4，初始种群和第 1 代合计评估 8 次，共 64 次语义读写。固定种子 `7` 时，Mock 示例的 8 个候选均可行。所选点温度为 79.43 °C，回流比 1.5，纯度 85.50%，热负荷 210.86 kW。这些数值用于核对程序行为。

先读 `feasible_evaluations`，再看 `best.feasible`、`best.decoded` 和 `pareto`。如果可行数为零，结果中保留的最低违约候选只用于诊断。`request_hash` 可用于对应原始评估记录。[优化器说明](docs/optimization-engine.md)

## 交付验收

| 验证范围 | 已核实的结果 |
|---|---|
| [源码基线 `28a1e66`](https://github.com/SUNHAOJUN22/AspenOps-Agent/commit/28a1e66ea20eb5793f1aa85ea6e6a1b711737578) | 同一源码树在 Linux、Python 3.12 下通过 2,332 项测试，无跳过。计入分支的总覆盖率为 95.42%，逆序与固定种子乱序复测均通过。 |
| 持续集成 | [Linux 质量检查与测试矩阵](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions/runs/49437594061)和 [Windows 控制面验证](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions/runs/49437594221)均通过。 |
| 独立安装 | wheel 与源码运行同一优化示例，结果 JSON 的 SHA-256 一致。通过 MCP stdio 提交的优化任务完成了检查点写入和未签名证据包核验。 |
| 正式交付与工程认证 | 该基线未附 `docs/DELIVERY_QUALIFICATION.json`。许可环境下的 Aspen Plus / HYSYS 模型验收仍为 **`PENDING_REAL_ASPEN_CERTIFICATION`**。 |

[质量报告](docs/quality-report.md)中的已验证归档基线仅用于对照，不是对任意后续提交的自动声明。核验其他版本时，请对照[对应提交的工作流](https://github.com/SUNHAOJUN22/AspenOps-Agent/actions)和[交付清单](README_ACCEPTANCE.md)。

## 执行架构

![AI 示意图，展示从请求校验、工作进程隔离到逐点判定和证据归档](docs/assets/ai-generated/architecture.png)

[变量注册表](src/aspenops_nexus/registry.py)将读写请求绑定到已核实的模型节点。[执行计划](src/aspenops_nexus/evaluation_plan.py)检查单位、权限和重复写入。[进程池](src/aspenops_nexus/pool.py)在私有模型快照中运行各点，[调度器](src/aspenops_nexus/scheduler.py)管理队列和重试，[结果校验](src/aspenops_nexus/evaluation.py)逐点判断是否接受。物性计算、设备方程和流程求解由实际模拟器与用户模型提供。

## 实际工作流与配置

### 接入已有模型

1. 按 [Windows 部署指南](docs/windows-setup.md)安装受支持的 COM 环境。同步依赖时为真实后端增加 `--extra windows`。用 `uv run aspenops doctor --probe` 查看可用接口。发现 ProgID 仅表示接口已注册。
2. 参考[环境模板](.env.example)设置实际进程的环境变量。为每个模型核实 [registry](examples/node-registry.example.json) 中的路径、标识符、单位和上下界。
3. 先运行一个有人工参考值的工况，逐项核对读回值、收敛状态和完整衡算。扩大批次前，按授权数、内存和稳定性确定并发。

| 配置 | 默认值 | 用法 |
|---|---|---|
| `ASPENOPS_BACKEND` / `ASPENOPS_MODE` | `mock` / `default` | 真实后端取 `aspen_plus` 或 `hysys`。`readonly` 禁止写入。 |
| `ASPENOPS_ALLOWED_ROOTS` / `ASPENOPS_STATE_DIR` | 空 / `var` | 真实后端要求绝对根目录，状态目录须在许可范围内并使用绝对路径。 |
| `ASPENOPS_LICENSE_SLOTS` / `ASPENOPS_MAX_WORKERS` | `1` / 许可槽数 | 管理员声明的许可上限和工作进程上限。 |
| `timeout_s` / `ASPENOPS_STARTUP_TIMEOUT_S` | 1200 / 90 秒 | 分别控制单点响应和工作进程启动。 |

[完整配置](src/aspenops_nexus/config.py) · [HYSYS 收敛条件](docs/hysys-convergence-contracts.md) · [许可环境验证](docs/real-aspen-certification.md)

### 提交长任务

在两个终端中使用同一状态目录。终端 A 启动调度器。

```bash
uv run aspenops scheduler
```

终端 B 提交请求并查询状态。以下命令适用于 Bash，PowerShell 可用 `ConvertFrom-Json` 提取 `.job_id`。

```bash
JOB_ID=$(uv run aspenops submit examples/guarded-mock-batch.example.json | python -c "import json,sys; print(json.load(sys.stdin)['job_id'])")
uv run aspenops job "$JOB_ID"
# 仅在需要取消时运行
uv run aspenops cancel "$JOB_ID" --grace-s 2
```

[持久请求](src/aspenops_nexus/durable_request.py)固定模型、注册表和检查点路径，记录 `paths_pinned` 和 `submission_cwd`。可恢复错误进入 `retry_wait`，重试耗尽后进入 `dead_letter`。

## 简洁技术路线

使用 MCP 时，安装 `agent` 扩展（`mcp>=1.30.0,<2`）。在独立终端或由客户端启动本地 stdio 服务。

```bash
uv sync --frozen --extra agent
uv run aspenops mcp
```

1. 调用 `system_info`，记录当前后端和 ProgID。
2. 调用 `list_semantic_variables`，核对当前模型的可读写变量。
3. 每次改变批次定义后，调用 `dry_run_request`，核查边界、必需输出和预算。
4. 长任务或超过 16 点时使用 `submit_batch`，依次用 `job_status` 和 `job_result` 查询。短批次可用 `run_batch_sync`。
5. 逐点核对 `ok=true`。任务状态 `completed` 只说明调度结束。
6. 保存结果并调用 `verify_evidence_bundle` 核验归档。

优化任务使用 `submit_optimization`、`optimization_status`、`optimization_result` 和 `cancel_optimization`。[MCP 工具实现](src/aspenops_nexus/mcp_server.py) · [服务生命周期](docs/assets/readme/mcp-runtime-lifecycle.svg)

<details>
<summary>展开运行顺序图、并发上限与工况判定公式</summary>

![AI 示意图，从环境发现和变量绑定到长任务提交与证据核验](docs/assets/ai-generated/roadmap.png)

$$
W_{\rm eff}=\min(W_{\rm request},W_{\max},L_{\rm declared}),\qquad
\mathrm{ok}=C_{\rm comm}\land C_{\rm engine}\land C_{\rm conv}\land C_{\rm finite}\land C_{\rm constraint}\land C_{\rm balance}.
$$

管理员设定许可槽数 $L_{\rm declared}$。程序取请求数、工作进程上限和许可槽数三者的最小值。各 $C$ 依次表示通信成功、引擎成功、收敛、数值有效、约束通过和衡算通过。只有请求中明确声明的条件参与判定。

</details>

## 流程设计检查

流程意图使用 `aspenops.flowsheet/v1`。DWSIM、IDAES 和 Modelica/FMI 执行适配器及通用 IR 编译器仍为 `planned`，尚未实现。示例的 v2 检查返回 `PLAN_ONLY`。流程图通过结构校验后，仍需在目标模拟器中建模并求解。[IR 说明](docs/process-intent-ir.md) · [适配器要求](docs/native-adapter-conformance.md)

<details>
<summary>生成流程检查报告和仪表板</summary>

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

v1 检查组件、设备、端口、流股、引用及资源上限，规范排序固定图身份。v2 另检查需求绑定、参数、组成、电荷、质量与 recycle 合同。`process-ir-dashboard.html` 展示合同检查。它不是外部模拟结果。原生构建须通过 manifest、schema、单位、事务、失败隔离、拓扑读回、签名资格和撤销检查，缺失证据时阻断。[受控构建](src/aspenops_nexus/native_builder.py)

</details>

## 原生失败隔离

<details>
<summary>工作进程、缓存和热启动的恢复规则</summary>

Worker 绑定协议版本、请求 ID 和结果 schema。真实后端用 Windows Job Object 监督。终止前核实 PID、创建时间、可执行文件指纹及后代关系，不终止用户独立运行的 Aspen。新句柄在身份核验前纳入清理责任，启动或替换中断仍清理已取得的 Worker。[所有权回归](tests/test_pool_startup_ownership.py) · [进程监督](src/aspenops_nexus/windows_job.py)

`timeout_s` 是单次 Worker 响应预算，不包含排队、启动、重建和证据打包的总耗时。超时返回 `worker_timeout` 并回收所属 Worker。周期点数／年龄、崩溃、协议错配和污染状态也有独立回收路径。替换增加 generation，不自动恢复旧实时状态。[Worker 实现](src/aspenops_nexus/worker.py)

### 缓存和实时状态

`reinitialize` 独立点支持持久缓存、`same_batch_dedup`、`inflight_singleflight`。SQLite WAL 与内存 LRU 减少重复读取，返回值深复制隔离。默认不缓存失败。启用 `ASPENOPS_CACHE_FAILURES` 仍拒绝通信／引擎失败和污染 Worker 结果。规范 JSON 使用 `allow_nan=False`。[缓存实现](src/aspenops_nexus/cache.py)

**缓存命中只返回独立历史结果**，不向当前 Worker 写回状态。`warm_start` 禁用缓存，要求单 Worker、同一 session、严格递增且唯一的 step，不能与冷点混用。跨调用／租约仍检查绑定。已派发步骤即使不收敛也消耗编号，派发前取消不消耗编号。`warm_start_session_mismatch`、`warm_start_step_not_increasing` 在读写前拒绝且保留原轨迹。session 标签不是用户身份认证。

关闭、替换、超时或失败冷初始化会使续算失效。`warm_start_state_lost` 后，只有当前 Worker **实际**完成通信／引擎成功且收敛的 `reinitialize` 才清除旧绑定。缓存冷结果不能恢复状态，约束接受仍单独判断。[热启动合同](tests/test_warm_start_session_binding.py)

</details>

## 数学与工程合同

<details>
<summary>单位换算、衡算容差、无量纲目标和评估预算</summary>

![AI 生成的算法示意图：有量纲观测、无量纲目标、有界 DE 与逐点衡算](docs/assets/ai-generated/algorithm.png)

**优化器示意图（AI 生成）。** 优化器产生待核验候选。搜索完成并不授予工程可行性。下列实现公式用于解释代码，精确公式、单位与误差含义以本节文本为准。

### 数值入口和单位

请求拒绝重复 JSON 键、非有限数值和解析时下溢成零的非零小数。优化器另拒绝布尔值、数值字符串、溢出及非零 Decimal/Fraction 下溢。调用方已经舍入成零的浮点值无法反推原数。[请求解析](src/aspenops_nexus/json_input.py) · [优化边界回归](tests/test_optimizer_numeric_inputs.py)

$$
y=\frac{a_sx+b_s-b_t}{a_t}.
$$

$x,y$ 分别为源、目标单位的数值，$a$ 为到共同基准的比例、$b$ 为偏移。它们只在 registry 支持的同一量纲间转换。绝对 $20\,{}^\circ\mathrm C$ 转为 $293.15\,\mathrm K$。$10\,{}^\circ\mathrm C$ 的温差尺度为 $10\,\mathrm K$，目标尺度不能加绝对温度偏移。[units.py](src/aspenops_nexus/units.py)

### 衡算残差和容差

各读回量 $q_i$ 先转换到共同 `base_unit`。$c_i$ 是有限无量纲系数，$b$ 是声明目标，$f$ 是尺度下限。

$$
r=\operatorname{fsum}(c_1q_1,\ldots,c_nq_n,-b),\quad
S=\max\left(\sum_i|c_iq_i|,f\right),\quad \rho=|r|/S,
$$

$$
\mathrm{passed}=\mathrm{valid}\land\left(|r|\le a_{\rm tol}\ \lor\ \rho\le r_{\rm tol}\right).
$$

$r,S,f,a_{\rm tol}$ 具有同一单位。$\rho,r_{\rm tol}$ 无量纲，$S$ 必须为正且不含 $|b|$。`valid` 先检查有限性、定义域和下溢。非零乘积下溢失败，非零比值下溢使用保守正上界并标注 `relative_upper_bound`。`constraint_non_finite` / `balance_non_finite` 表示无效证据，`constraint_failed` / `balance_failed` 表示声明检查不通过。其他标量约束保留自己的运算符与容差。[evaluation.py](src/aspenops_nexus/evaluation.py)

### 无量纲目标和有限搜索预算

$$
z_j=\sigma_j\frac{y_j-r_j}{s_j},\quad J=\sum_jw_jz_j,\quad s_j>0,\ w_j>0.
$$

$y_j,r_j,s_j$ 分别是目标值、参考值和同单位的正尺度。$\sigma_j=+1$ 为最小化、$-1$ 为最大化。$z_j,J,w_j$ 无量纲。可行解优于不可行解。可行解比较目标，不可行解比较诊断违约量，后者不是统一物理单位的工程损失。

DE/rand/1/bin 在声明边界内采用 $v_d=a_d+F_m(b_d-c_d)$，其中 $a_d,b_d,c_d$ 与变量 $x_d\in[\ell_d,h_d]$ 同单位，$F_m$ 无量纲。正常、未取消的执行中，种群 $P\ge4$、预算 $B\ge P$、请求代数 $G\ge0$ 给出

$$
G_*=\min\left(G,\left\lfloor\frac{B-P}{P}\right\rfloor\right),\qquad
N_{\rm eval}=P(1+G_*)\le B.
$$

不足完整一代的剩余预算不启动下一代。$P,B,G,N_{\rm eval}$ 是整数计数。缓存可能减少实际求解次数，所以候选评估数不能当作真实引擎运行数。算法不保证全局最优，DE 种群也不是热力学系综。[optimizer.py](src/aspenops_nexus/optimizer.py) · [优化指南](docs/optimization-engine.md)

</details>

## 统计力学背景与七仓总路线

<details>
<summary>项目关系、正则系综和开放体系物种衡算</summary>

![AI 生成的七仓技术总路线：独立仓库、建议交接与物理背景公式](docs/assets/ai-generated/seven-repo-roadmap.png)

**跨项目示意图（AI 生成）。** 七仓保持独立。虚线是建议接口，不是已实现的端到端运行链。图中统计力学、反应速率与不确定性公式用于解释科学背景。AspenOps 没有配分函数、速率常数或协方差传播求解器。

固定 $N,V,T$ 且 $T>0$ 的正则平衡体系，可用微观态能量 $E_i$ 定义

$$
\beta=(k_BT)^{-1},\quad Z=\sum_i e^{-\beta E_i},\quad
p_i=Z^{-1}e^{-\beta E_i},\quad
F=-k_BT\ln Z=U-TS,\quad S=-k_B\sum_i p_i\ln p_i.
$$

$k_B$ 为 Boltzmann 常数，$E_i,U,F$ 为焦耳，$T$ 为开尔文，$S$ 为焦耳每开尔文，$p_i,Z$ 无量纲，$U=\sum_i p_iE_i$。这里的能量属于微观体系，不是摩尔能量。摩尔形式应使用 $R$。熵是物理统计量，不能当作 Agent 信心或候选搜索评分。[Tong：正则系综与自由能](https://www.damtp.cam.ac.uk/user/tong/statphys/statmechhtml/S1.html)

对开放反应单元，物种积累的一般关系是

$$
\frac{dn_i}{dt}=\dot n_{i,\rm in}-\dot n_{i,\rm out}+V\sum_a\nu_{ia}r_a.
$$

$n_i$ 为物种摩尔数，$\dot n_i$ 为摩尔每秒，$V$ 为立方米，$r_a$ 为单元内均匀或体积平均的反应进度速率，单位为摩尔每立方米每秒，$\nu_{ia}$ 为无量纲计量数。稳态令左端为零，但反应体系的总摩尔流量不必守恒。这是模型审核背景。软件只能检查请求中声明且可观测的线性项，实际质量与能量守恒仍需完整流股和传递项。

四幅图的[提示词与字节来源](docs/assets/ai-generated/README.md)可以核对。二十三幅旧工程 SVG 保留在[历史图集](docs/assets/README.md)，[旧中文 hero](docs/assets/readme-vnext/hero.zh-CN.svg)仅作历史普通链接。所有当前说明图均使用上述原生 AI PNG。

</details>

## 优化建议与使用边界

<details>
<summary>如何建立优化范围、评估并发和复测性能</summary>

先提升结果可信度，再增加吞吐量。可按下表安排验证。

| 优先级 | 可执行改进 | 验证依据 |
|---|---|---|
| 1. 模型与物理边界 | 补全真实 registry、Golden Cases、物料／能量项及工程容差 | 许可 Windows 运行、原始点结果、工程师接受 |
| 2. 有效搜索域 | 先小规模冷点确认可行区，固定参考值和单位尺度，再扩大 LHS／DE | 可行比例、失败类别、预算及候选 trace |
| 3. 减少重复工作 | 对独立冷点启用缓存／去重。减少未使用输出和 registry 读取 | 摘要一致性、操作计数与数值等价 |
| 4. 按证据提高并发 | 从单 Worker 开始，按真实许可、内存和稳定性逐步扩容 | 同环境测量、完整失败记录。不以 Mock 时间宣称 Aspen 加速 |
| 5. 扩展求解器 | 为每个计划适配器实现并执行 conformance 合同 | manifest、单位、事务、失效隔离和目标版本见证 |

```bash
uv run aspenops benchmark --points 4 --workers 1,2
uv run python scripts/measure_cli_startup.py --output var/ci/cli-startup.json
uv run python scripts/measure_operation_counts.py --output var/ci/operation-counts.json
uv run python scripts/measure_job_store_queries.py --output var/ci/job-store-query-plan.json
```

`cli-startup.json`、`operation-counts.json`、`job-store-query-plan.json` 应与同环境、同负载的重复测量一起解释。[Performance Audit V2](docs/performance-audit-2026-07-27-v2.md)是历史对照。没有新测量时不声明性能改善。装置安全、物性模型适用性和工厂级认证不由本代码授予。

</details>

## 开发与故障定位

实现位于 `src/aspenops_nexus/`，请求在 `examples/`，行为回归在 `tests/`，审计／打包／测量在 `scripts/`。[CONTRIBUTING](CONTRIBUTING.md)列出完整开发门禁。

| 现象 | 首先检查 |
|---|---|
| 预检失败 | 允许路径、registry 权限、单位、边界、预算和必要输出 |
| `worker_timeout` | 响应预算、求解状态和回收证据。终止不意味着收敛 |
| 热启动失败 | 活跃 session、最后已派发 step、当前 Worker 是否实际冷初始化 |
| `balance_underflow` 或有限性失败 | 原始数值、量级、缺失项和派生溢出。不能把非零量改成零 |
| 长期 pending | scheduler 是否运行、两端是否共享状态目录 |
| 证据／许可失败 | 目标 SHA、信任根、有效期、撤销状态及原始阻断日志 |

[Apache-2.0](LICENSE) 覆盖本仓库代码。Aspen Plus、Aspen HYSYS、Windows、客户模型和商业工艺数据遵循各自许可与使用要求。

## 复现软件验证

仓库长期维护 `main`。以下命令使用 CI 固定的 uv 0.11.16 和 Python 3.12。每次交付均需将测试、构建和签名记录与实际提交对应。

<details>
<summary>本地测试、构建和 GitHub Actions 证据</summary>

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

CI 审计 Linux 与 Windows、Python 3.11、3.12、3.13 六种冻结依赖组合，另执行 Bandit `1.9.4` high/high 和 Python 3.12 逆序／固定随机顺序测试。`ci.yml` 使用 `ubuntu-24.04`，`windows-control-plane.yml` 使用 `windows-2025`。另有 `generate-performance-evidence.yml` 和 `licensed-aspen-certification.yml`，具体执行矩阵以工作流为准。

手动工作流在 `actions/checkout` 前检查 `refs/heads/main`，非 main 显式失败并返回 status 2。候选／基线使用 `detached` worktree。许可作业在受保护、自托管 Windows 上串行执行，要求 `expected_head_sha == GITHUB_SHA`，记录 `GITHUB_RUN_ID`、`GITHUB_RUN_ATTEMPT`、`LICENSED_EVIDENCE_DIR`、`run-metadata.txt` 和 `job_status`。证据位于 `RUNNER_TEMP` / `${{ runner.temp }}`，工件名含 `github.run_id` / `github.run_attempt`。许可上传使用 `aspenops-licensed-artifact` 和 `if-no-files-found: error`。[许可控制面](docs/licensed-certification-control-plane.md)

软件、Windows 控制面和许可证据面板应分别读取。真实引擎 Golden Cases、签名证据与工程师接受缺一不可。长时稳定性需记录实际活动时间和循环结果。一次回归不证明六小时完成。[验收清单](README_ACCEPTANCE.md) · [完整交付流程](docs/delivery-acceptance.md)

[面板生成器](scripts/render_test_dashboard.py)读取本次运行的 JUnit 与覆盖率工件，分别输出 `test-dashboard-quality.html`、`test-dashboard-windows.html` 和 `test-dashboard-licensed.html`。面板只汇总所提供证据。缺失、跳过或失败的检查保留其状态。

</details>

## 确定性交付包

<details>
<summary>生成可复核的源码包、SBOM 和摘要</summary>

运行包绑定请求、结果、模型／registry 和环境摘要。读取时拒绝危险路径、重复声明、超限成员与摘要错配。SHA-256 证明指定字节身份，Ed25519 还需要外部可信公钥。包内自带公钥不能自行成为信任根。[证据实现](src/aspenops_nexus/provenance.py)

`scripts/build_delivery_bundle.py` 要求干净 Git tree 和真实当前 SHA，生成排序成员、规范时间戳的 `aspenops-source-<sha12>.zip`、`aspenops-handover-<sha12>.zip`、`aspenops-sbom-<sha12>.spdx.json`（`SPDX-2.3`）及 `SHA256SUMS`。

```bash
# 在已提交、已验证的干净 main 上执行
uv run python scripts/build_delivery_bundle.py \
  --root . --output-dir var/delivery --source-sha "$(git rev-parse HEAD)"
uv run python scripts/verify_delivery.py \
  --root . --require-current-qualification \
  --output var/ci/delivery-acceptance-current.json
```

`--require-current-qualification` 需要当前来源的合格证据记录。仅生成 ZIP 不授予 PASS。完整性、来源真实性和工程适用性分别判断。[交付包格式](docs/delivery-bundle.md)

</details>

<!-- CURRENT_MAIN_ACCEPTANCE_V2:START -->
## 可再生实现索引

本索引由 `scripts/refresh_current_main_readme.py --write` 生成，使用 `--check` 检查固定点。正文中的数理定义与可执行流程是主要使用说明；下列源文件与历史概念图保留用于追溯。

[`src/aspenops_nexus/process_ir.py`](src/aspenops_nexus/process_ir.py) · [`src/aspenops_nexus/models.py`](src/aspenops_nexus/models.py) · [`src/aspenops_nexus/pool.py`](src/aspenops_nexus/pool.py)

[历史中文代码合同图](docs/current-main/aspenops-current-main-zh.svg)

软件门禁不等于真实 Aspen Plus/HYSYS 工程认证；外部状态保持 PENDING_REAL_ASPEN_CERTIFICATION。

<!-- CURRENT_MAIN_ACCEPTANCE_V2:END -->
