# MechEDA-Sync

> 基于嘉立创 EDA 专业版（`.eprj3` / `lceda-pro` CLI）与开源 OpenCASCADE 内核（`build123d`）的板壳机电热双向协同求解器。

## 适用范围与核心特性

- **明确边界（v1.0）**：面向**正交刚性单板 PCB** 的上下两半对合壳体协同设计；对局部小缺口板支持显式 `--envelope-box` 降级；对 FPC、多板、斜边侧出接口、非正交凹板等显式以 `ERR_UNSUPPORTED_BOARD_GEOMETRY` 拦截（详见 [SKILL.md](./SKILL.md) 第 0 节）。
- **确定性内核（零幻觉）**：几何量测、精确 B-rep 三维布尔干涉体积（判据 `<= 1e-6 mm³`）、分基准公差堆叠（Worst-Case & RSS，`delta_float` 永不入根号）、热阻网络、规则门禁与原生 DRC 差分校验均由确定性 Python 工具与 `lceda-pro` CLI 执行。
- **两层工具形态**：
  - **纯离线 CLI**：`mecheda extract / solve / build-cad / verify / writeback / doctor`，不依赖云端大模型即可复现全链路；
  - **生态接入层**：标准 [SKILL.md](./SKILL.md) 契约与 MCP Server（P7 落地）。
- **按制造工艺匹配交付物**：
  - `3d_print_resin` / `3d_print_nylon`：单件下单级 `upper_shell.stl` + `lower_shell.stl`（单实体水密 + 离散容差固化）+ `assembly_check.step`；
  - `cnc_alu` / `injection_mold`：B-rep `upper_shell.step` + `lower_shell.step` + `assembly_check.step`（附工艺专属 DFM 校核，不宣称覆盖 CAM 刀路与模流设计）。
- **事务化 `.eprj3` 安全回写**：写前自动生成 `.eprj3.bak` 备份、原子替换、输出 `drc_before` vs `drc_after` 差分与变更清单，依据布线状态分流 Level 1 / Level 2（已布线板须显式 `--allow-ripup`）。

## 当前里程碑与可复现基线

- **当前进度**：**P5.1（环境排雷 + 建仓 + 契约加固）已完成**，下一步进入 **P6（首个真实 `.eprj3` 端到端垂直切片 + `shell_spec` / `rule_check_report` Schema 冻结）**。
- **已验证工具链锁定基线（Windows x64）**：
  - `CPython 3.12.16`（`uv 0.13.13` 独立 `.venv`）
  - `build123d 0.14.0` / `cadquery-ocp-novtk 8.0.1.1.0`
  - `shapely 2.2.0` / `jsonschema 4.26.0` / `pyyaml 6.0.4` / `pytest 9.2.0` / `mcp 2.3.0`
  - `lceda-pro 4.1.126`（P1 已实测探查，见 [docs/03_eprj3_probe_notes.md](./docs/03_eprj3_probe_notes.md)）
- **当前自动化测试基线**：`pytest` **10 passed**（覆盖 `build123d` B-rep 重叠 `500.0 mm³` / 分离 `0.0 mm³` 布尔校验、STEP 导出回读、单件 STL 导出、8 类 `ERR_*` + 2 类 `WARN_*` 序列化、`board_features.schema.json` Draft 2020-12 校验与 `constraints_v1.json` 29 条规则完整性校验）。完整三案例与异常拦截实测报告将在 P6–P7 随业务模块一并落盘。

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
├── pyproject.toml                  # 包配置与 mecheda CLI 入口（mecheda -> src）
├── docs/
│   ├── 01_interfaces_and_rules.md  # 接口契约、公差/热阻公式与异常码真相源（v1.4）
│   ├── 02_handoff_board.md         # 阶段进度与交接看板
│   ├── 03_eprj3_probe_notes.md     # lceda-pro CLI 与真实 .eprj3 探查记录
│   ├── 04_sw_preferences.md        # SolidWorks 个人画壳结构参数默认预设
│   ├── constraints_v1.json         # 29 条可机算工程规则与 4 套工艺配置
│   └── schemas/                    # 冻结 JSON Schema（board_features 已冻结；其余 P6 冻结）
├── src/                            # 映射为 Python 包 `mecheda`
│   ├── errors.py                   # 8 类 ERR_* + 2 类 WARN_* 标准错误码与诊断结构
│   ├── cli.py                      # 离线确定性 CLI 入口
│   ├── eda/                        # .eprj3 提取、事务化分层回写与 lceda-pro 封装（P6）
│   ├── cad/                        # build123d 参数化壳体、STL/STEP 导出与干涉检测（P6）
│   ├── solver/                     # 分基准公差链、热阻网络、规则门禁与 Pareto 求解（P6）
│   └── mcp/                        # 标准 MCP Server 封装（P7）
└── tests/                          # 单元测试、几何冒烟与契约校验集
```
