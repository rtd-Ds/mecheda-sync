# MechEDA-Sync

> 基于嘉立创 EDA 专业版（`.eprj3` / `lceda-pro` CLI）与开源 OpenCASCADE 内核（`build123d`）的板壳机电热双向协同求解器。

## 适用范围与核心特性

- **明确边界（v1.0）**：面向**正交刚性单板 PCB** 的上下两半对合壳体协同设计；对局部小缺口板支持显式 `--envelope-box` 降级；对 FPC、多板、斜边侧出接口、非正交凹板等显式以 `ERR_UNSUPPORTED_BOARD_GEOMETRY` 拦截（详见 [SKILL.md](./SKILL.md) 第 0 节）。
- **确定性内核（零幻觉）**：几何量测、精确 B-rep 三维布尔干涉体积（判据 `<= 1e-6 mm³`）、分基准公差堆叠（Worst-Case & RSS，`delta_float` 永不入根号）、热阻网络、规则门禁与原生 DRC 差分校验均由确定性 Python 工具与 `lceda-pro` CLI 执行。
- **两层工具形态**：
  - **纯离线 CLI**：`mecheda extract / solve / explore / build-cad / verify / writeback / run-case / doctor`，不依赖云端大模型即可复现全链路；
  - **生态接入层**：标准 [SKILL.md](./SKILL.md) 契约与 **8 个标准 MCP 工具**（`mecheda-mcp`，官方 MCP Python SDK 2.x，stdio 传输，可与官方 `lceda-pro --mcp` 同时挂载）。
- **按制造工艺匹配交付物**：
  - `3d_print_resin` / `3d_print_nylon`：单件下单级 `upper_shell.stl` + `lower_shell.stl`（单实体水密 + 离散容差固化）+ `assembly_check.step`；
  - `cnc_alu` / `injection_mold`：B-rep `upper_shell.step` + `lower_shell.step` + `assembly_check.step`（附工艺专属 DFM 校核，不宣称覆盖 CAM 刀路与模流设计）。
- **事务化 `.eprj3` 安全回写**：写前自动生成 `.eprj3.bak` 备份、原子替换、输出 `drc_before` vs `drc_after` 差分与变更清单，依据布线状态分流 Level 1 / Level 2（已布线板须显式 `--allow-ripup`）。

## 验收指标与三大可复现工程案例

| 案例 | 工艺 / 目标 | 外壳外廓 (mm) | 关键优化结果 | `C03` 干涉体积 | `E09` 三方偏差 | 29 条规则 | 回写 | 验收报告 |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| 案例 1：最小系统极限缩体 | `3d_print_resin` / `compact` | `55.6 × 39.6 × 8.8` | 体积 **-25.66%**（目标 `<= -20%`） | `0.000000 mm³` | `0.0001 mm` | `fail = 0` | Level 1 | [report.md](./docs/evidence/case1_compact_mcu/report.md) |
| 案例 2：功率模块 3.5W 高热流散热 | `cnc_alu` / `thermal_coupled` | `93.9 × 68.9 × 15.5` | 导热凸台+盲槽鳍片，壳温 `54.03 °C` / 最高结温 `106.33 °C`（较树脂基线降温 `> 180 °C`） | `0.000000 mm³` | `0.0001 mm` | `fail = 0` | Level 1 | [report.md](./docs/evidence/case2_power_thermal/report.md) |
| 案例 3：车载 CAN 法兰与接口重排 | `3d_print_nylon` / `flange_mount` | `79.5 × 54.5 × 17.6` | 外延法兰 + `J2` 重排 `+3.0 mm` | `0.000000 mm³` | `0.0001 mm` | `fail = 0` | Level 2（授权拆线） | [report.md](./docs/evidence/case3_can_flange/report.md) |

- **一键复现**：`mecheda run-case examples/<case>/case.yaml --out-dir out/<case>`（无 `lceda-pro` 登录环境可加 `--skip-cli-verify`，回写状态如实标为 `committed_unverified`）。
- **异常拦截证据集**：14 条自动化用例 100% 覆盖全部 8 类 `ERR_*` 与 2 类 `WARN_*`，详见 [error_interception_report.md](./docs/evidence/error_interception_report.md)。

> [!NOTE]
> 三大案例的 `.eprj3` 为按官方 `.epcb2` 格式手工构造的可公开复现工程（器件热参数引自 ST `DS0422` / NXP `TJA1050T` / Laird `Tflex 300` 规格书），不含第三方版权工程。真实工程 `BLDC_Controller.eprj3` 上的垂直切片实测见 [02_handoff_board.md](./docs/02_handoff_board.md) P6 记录。

## MCP Server 接入

```powershell
# stdio MCP Server（8 个工具：mecheda_doctor / extract / solve / explore_pareto / build_cad / verify / writeback / run_case）
.venv\Scripts\mecheda-mcp.exe

# 真实 stdio 传输自检
.venv\Scripts\python.exe scripts\mcp_stdio_smoke.py
```

宿主配置示例见 [docs/mcp_config.example.json](./docs/mcp_config.example.json)。

## 当前里程碑与可复现基线

- **当前进度**：**P9.1–P9.2（工业级 3D 外壳几何精修 + 动态热模型/Pareto 探索器/Level 1 精细禁布回写）已完成**，下一步进入 P9.3–P9.4 真板 `.eprj3` 重铸与自动 SVG 工程图生成。
- **已验证工具链锁定基线（Windows x64）**：
  - `CPython 3.12.16`（`uv 0.13.13` 独立 `.venv`）
  - `build123d 0.14.0` / `cadquery-ocp-novtk 8.0.1.1.0`
  - `shapely 2.2.0` / `jsonschema 4.26.0` / `pyyaml 6.0.4` / `pytest 9.2.0` / `mcp 2.3.0`
  - `lceda-pro 4.1.126`（P1 & P8.1 已实测探查，见 [docs/03_eprj3_probe_notes.md](./docs/03_eprj3_probe_notes.md)）
- **当前自动化测试基线**：`pytest` **62 passed**（含公式黄金单测、垂直切片、红队回归、工业 CAD 几何精修、Pareto 多方案探索与精细回写、三大工程案例、14 条异常拦截语料与 8 工具 MCP Server 集成测试）。

## 快速开始（Python 3.12 + `uv`）

```powershell
# 1. 创建独立 Python 3.12 虚拟环境
uv venv --python 3.12 .venv

# 2. 安装项目与开发依赖
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"

# 3. 运行自动化测试
.venv\Scripts\pytest.exe -v

# 4. 查看 CLI 帮助
.venv\Scripts\mecheda.exe --help
```

## 目录结构

```text
mecheda-sync/
├── AGENTS.md                       # 工程总规约
├── SKILL.md                        # 自包含 Agent Skill 契约（范围/输入/流程/错误码/验收）
├── pyproject.toml                  # 包配置与 mecheda / mecheda-mcp 入口（mecheda -> src）
├── docs/
│   ├── 01_interfaces_and_rules.md  # 接口契约、公差/热阻公式与异常码真相源（v1.5）
│   ├── 02_handoff_board.md         # 阶段进度与交接看板
│   ├── 03_eprj3_probe_notes.md     # lceda-pro CLI 与真实 .eprj3 探查记录
│   ├── 04_sw_preferences.md        # SolidWorks 个人画壳结构参数默认预设
│   ├── constraints_v1.json         # 29 条可机算工程规则与 4 套工艺配置
│   ├── evidence/                   # 三大案例验收报告 + 异常拦截证据集
│   ├── references/                 # 官方资料事实核对索引（大文件已 .gitignore）
│   └── schemas/                    # 冻结 JSON Schema（board_features / shell_spec / rule_check_report）
├── examples/                       # 三大可一键复现工程案例（case.yaml + .eprj3）
├── scripts/                        # MCP stdio 自检等辅助脚本
├── src/                            # 映射为 Python 包 `mecheda`
│   ├── errors.py                   # 8 类 ERR_* + 2 类 WARN_* 标准错误码与诊断结构
│   ├── cli.py                      # 离线确定性 CLI 入口
│   ├── runner.py                   # run-case 一键案例流水线与验收报告生成
│   ├── eda/                        # .eprj3 提取、事务化分层回写与 lceda-pro 封装
│   ├── cad/                        # build123d 参数化壳体、STL/STEP 导出与干涉检测
│   ├── solver/                     # 分基准公差链、热阻网络、规则门禁
│   └── mcp/                        # 标准 MCP Server（MCPServer 2.x，stdio）
└── tests/                          # 单元/集成/案例/异常语料/MCP 测试集
```
