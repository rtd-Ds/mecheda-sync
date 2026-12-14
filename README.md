# MechEDA-Sync

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab?logo=python&logoColor=white)](./pyproject.toml)
[![OpenCASCADE / build123d](https://img.shields.io/badge/CAD-build123d%20%2F%20OpenCASCADE-0ea5e9)](./src/cad/enclosure_builder.py)
[![JLCEDA Pro CLI](https://img.shields.io/badge/EDA-JLCEDA%20Pro%204.1.126%20CLI-16a34a)](./docs/03_eprj3_probe_notes.md)
[![MCP SDK 2.x](https://img.shields.io/badge/MCP-8%20Tools%20(stdio)-7c3aed)](./src/mcp/server.py)
[![Live DRC 0->0](https://img.shields.io/badge/Live%20DRC-0%20%E2%86%92%200%20Committed-059669)](./docs/evidence/case2_power_thermal/report.md)
[![C03 Interference](https://img.shields.io/badge/C03%20B--rep-0.000000%20mm%C2%B3-0284c7)](./src/cad/verifier.py)

> **#嘉立创EDA AI生态热身赛** · 基于嘉立创 EDA 专业版（`.eprj3` / `lceda-pro` CLI）与开源 OpenCASCADE 内核（`build123d`）的**板壳机电热双向协同求解器**。

---

## 双向闭环架构

```mermaid
flowchart LR
    A[嘉立创 EDA 专业版<br/>.eprj3 多文档工程] -->|extract / --live-cli STEP| B[board_features.json<br/>正交校验 · 叠层 · 连接器推断]
    B --> C{确定性求解内核<br/>零大模型心算}
    C -->|C01 分基准 WC/RSS<br/>D01-D03 热阻网络| D[shell_spec.json<br/>工艺自适应参数]
    C -->|4工艺 × 多目标| E[pareto_report.json<br/>4维前沿 + AI否决台账]
    D -->|build123d / --pcba-step| F[单件水密 STL + 装配 STEP<br/>+ 自动 SVG 工程剖面图]
    F -->|verify 29条规则| G[C03 = 0.000000 mm³<br/>A17 2-流形 · E09 = 0.0000 mm]
    G -->|Level 1 禁布环/限高<br/>Level 2 授权拆线重排| H[事务回写 .epcb2<br/>.bak 备份 + format validate]
    H -->|无头 lceda-pro DRC<br/>0 → 0 门禁| A
```

---

## 核心工程能力与边界声明

- **明确适用边界（v1.0）**：面向**正交刚性单板 PCB** 的上下两半对合工业外壳协同设计；对局部小缺口板支持显式 `--envelope-box` 降级（凹面积 `<= 15%`）；对 FPC 柔性板、多板、斜边侧出接口、严重凹异形板等显式以 `ERR_UNSUPPORTED_BOARD_GEOMETRY` 拦截（详见 [SKILL.md](./SKILL.md) 第 0 节）。
- **确定性内核（零幻觉）**：几何量测、精确 B-rep 三维布尔干涉体积（`C03 <= 1e-6 mm³`）、分基准公差堆叠（`C01` Worst-Case & RSS，`delta_float` 永不入根号）、动态表面积热阻网络 + 材料 HDT 热变形门禁（`D01`–`D03` / `E02`）、29 条规则门禁与真机 `lceda-pro` DRC 差分校验均由确定性 Python 工具执行。
- **工业级 3D 几何与自动工程制图**：
  - 支持 `cnc_alu` **内顶导热凸台精确压紧导热垫（25% 压缩率）+ 外顶盲槽散热鳍片**、毛坯期顶底圆角/CNC 倒角、构造式开孔 45° 引导喇叭口 + 安全夹紧插头沉台、外腰线止口局部加厚、真 45° 等边三角斜肋加强筋（含防撞近壁桥接）及无孔板 `board_edge_slot` 夹板卡槽；
  - 每次 `mecheda run-case` 自动生成纯矢量 `enclosure_orthographic_section.svg`（带尺寸标注俯视图 + Z 向剖面）与 `tolerance_and_pareto.svg`（`C01` 公差瀑布 + 4 维 Pareto 散点图）嵌入验收报告。
- **两层工具形态（离线兜底 + 标准 MCP 生态）**：
  - **纯离线 CLI**：`mecheda extract / solve / explore / build-cad / verify / writeback / run-case / doctor`，不依赖云端大模型即可 100% 复现全链路；可选 `--live-cli --export-step` 与 `--pcba-step` 无缝衔接真机精细 PCBA STEP；
  - **生态接入层**：标准 [SKILL.md](./SKILL.md) 与 **8 个标准 MCP 工具**（`mecheda-mcp`，官方 MCP Python SDK 2.x，stdio 传输，与官方 `lceda-pro --mcp` 并存分工）。
- **事务化 `.eprj3` 双向安全回写**：自动生成非破坏性 `.bak` 备份，Level 1 写入全局限高区、螺丝柱防压碎禁布环（Shapely 防误报自动降级）与导热凸台局部限高区；Level 2 支持已布线板授权（`--allow-ripup`）器件迁移与局部扇出拆线；经 `lceda-pro format validate --lenient`（`error=0`）+ 无头 `pcb_Drc.checkDetailed()`（`0 → 0`）门禁，任意异常自动全量回滚。

---

## 验收指标与三大真实多文档工程案例（真机 DRC `committed`）

| 案例 | 工艺 / 目标 | 外壳外廓 (mm) | 改前被否决 vs 改后实测结果 | `C03` 干涉体积 | `E09` 三方偏差 | 29 条规则 | 真机回写 & DRC | 验收报告 |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **案例 1：最小系统极限缩体** | `3d_print_resin` / `compact` | `55.6 × 39.6 × 8.8` | 外包络体积 **-25.66%**（目标 `<= -20%`），单件水密 STL 直出嘉立创 3DP | `0.000000 mm³` | `0.0000 mm` | `fail = 0` | `Level 1` · `committed` (`DRC 0 → 0`) | [report.md](./docs/evidence/case1_compact_mcu/report.md) |
| **案例 2：3.5W 功率模块热耦合** | `cnc_alu` / `thermal_coupled` | `93.9 × 68.9 × 15.5` | **树脂基线被 `D01/D02` 否决**（`T_j=293.6°C` / 超 HDT `46°C`）→ **CNC 铝导热凸台+蓝垫+10槽鳍片**降温 **`-187.29°C`**（壳温 `54.03°C` / 最高结温 `106.33°C`） | `0.000000 mm³` | `0.0000 mm` | `fail = 0` | `Level 1` · `committed` (`DRC 0 → 0`) | [report.md](./docs/evidence/case2_power_thermal/report.md) |
| **案例 3：车载 CAN 法兰与重排** | `3d_print_nylon` / `flange_mount` | `79.5 × 54.5 × 17.6` | PA12-HP 外延安装法兰 + 已布线板 Level 2 授权拆线重排 `J2 +3.0 mm` | `0.000000 mm³` | `0.0000 mm` | `fail = 0` | `Level 2` · `committed` (`DRC 0 → 0`) | [report.md](./docs/evidence/case3_can_flange/report.md) |

- **异常拦截证据集**：14 条声明式自动化语料 100% 覆盖全部 **8 类 `ERR_*`**（退出码 `10–17`）与 **2 类 `WARN_*`**，详见 [error_interception_report.md](./docs/evidence/error_interception_report.md)。
- **真板多文档工程说明**：`examples/case1~3` 均由 [scripts/build_authentic_case_projects.py](./scripts/build_authentic_case_projects.py) 按官方 `.epcb2` 规范构建（完整内嵌 `SYMBOL` + `FOOTPRINT` 真实 SMD/THT `PAD` 与丝印 + `DEVICE` 立创 C 编号与实测高度 + `PCB` 1.6mm `LAYER_PHYS` 物理叠层与 2 层零冲突布线），经真机 `lceda-pro 4.1.126` 实测 `format validate error=0` 且无头 DRC `0 → 0`（器件热参数引自 ST `DS0422` / NXP `TJA1050T` / Laird `Tflex 300` 官方规格书）。

---

## 自动工程制图与量化可视化预览

### 案例 2（核心代表）：CNC 6061 导热凸台压紧导热垫剖面图 & 跨工艺 Pareto 否决前沿

![案例2 外壳俯视图与Z向中心剖面图](./docs/evidence/case2_power_thermal/assets/enclosure_orthographic_section.svg)

![案例2 C01公差堆叠瀑布与多工艺Pareto前沿](./docs/evidence/case2_power_thermal/assets/tolerance_and_pareto.svg)

<details>
<summary>展开查看：案例 1（极限缩体 -25.66%）与案例 3（SLS 尼龙外延法兰）自动矢量工程图</summary>

#### 案例 1：`3d_print_resin / compact`（55.6 × 39.6 × 8.8 mm）
![案例1 外壳俯视图与Z向中心剖面图](./docs/evidence/case1_compact_mcu/assets/enclosure_orthographic_section.svg)
![案例1 C01公差堆叠与Pareto前沿](./docs/evidence/case1_compact_mcu/assets/tolerance_and_pareto.svg)

#### 案例 3：`3d_print_nylon / flange_mount`（79.5 × 54.5 × 17.6 mm）
![案例3 外壳俯视图与Z向中心剖面图](./docs/evidence/case3_can_flange/assets/enclosure_orthographic_section.svg)
![案例3 C01公差堆叠与Pareto前沿](./docs/evidence/case3_can_flange/assets/tolerance_and_pareto.svg)

</details>

---

## AI 生态接入：8 工具 MCP Server 与自然语言交互示例

```powershell
# 启动 stdio MCP Server（8 个工具：mecheda_doctor / extract / solve / explore_pareto / build_cad / verify / writeback / run_case）
.venv\Scripts\mecheda-mcp.exe

# 真实 stdio 传输冒烟自检
.venv\Scripts\python.exe scripts\mcp_stdio_smoke.py
```

宿主配置示例（与官方 `lceda-pro --mcp` 并存）见 [docs/mcp_config.example.json](./docs/mcp_config.example.json)。

**自然语言交互范例（Agent 调用 `mecheda_explore_pareto` + `mecheda_run_case`）**：
> **User**：“这块 3.5W 功率驱动板（`power_thermal.eprj3`）我想先打个光敏树脂外壳测试，行不行？不行的话帮我选一个最优散热方案并把禁布区写回 PCB。”  
> **Agent（调用 `mecheda_extract` → `mecheda_explore_pareto`）**：“已通过确定性求解器横评 12 组工艺×目标组合：**光敏树脂 9000R 被规则 `D01/D02/E02` 明确否决**（`U1/Q1` 最高结温飙至 `293.62 °C`，外壳壁温 `53.99 °C` 超过 9000R 的 `46.0 °C` 热变形温度）。4 维 Pareto 前沿推荐切换为 **`cnc_alu / thermal_coupled`**（内顶双导热凸台精确压紧 `1.50 mm` 25% 压缩率导热垫 + 外顶 10 槽散热鳍片，壳温降至 `54.03 °C`、最高结温 `106.33 °C`）。现已通过 `mecheda_build_cad` + `mecheda_verify`（`C03=0.000000 mm³`）并通过 `mecheda_writeback(level=1)` 将 4 个螺丝柱防压碎禁布环与 `U1/Q1` 导热凸台局部限高区安全写回工程，真机无头 DRC `0 → 0`。”

---

## 第三方权威实拍背书（`docs/assets/`）

> 本机 **SolidWorks Design Premium 2026 SP0.0** 实测导入案例 2 生成的 `assembly_check.step`，执行全装配体剖面与干涉检查结果为 **「无干涉（0.00 mm³）」**；**嘉立创 EDA 专业版**客户端实测直接打开回写后的 `power_thermal.eprj3`，清晰呈现全局限高区 `MechEDA_MaxH_9.40mm`、四角八边形螺丝柱防压碎禁布环与 `U1`/`Q1` 导热凸台约束区。

### 1. SolidWorks 2026 案例 2 导热凸台竖剖面 + 干涉检查「无干涉」实拍

![SolidWorks 案例2 导热凸台剖面与无干涉实拍](./docs/assets/sw_case2_pedestal_section_interference.png)

### 2. SolidWorks 2026 案例 2 水平剖视（四角螺丝柱 + 两端 `45°` 开孔喇叭口 + 外腰线止口）

![SolidWorks 案例2 水平剖视螺丝柱与45度开孔实拍](./docs/assets/sw_case2_horizontal_boss_cutout_section.png)

### 3. 嘉立创 EDA 专业版打开回写工程（四角螺丝柱禁布环 + 限高区）实拍

![嘉立创 EDA 专业版回写禁布环与限高区实拍](./docs/assets/lceda_writeback_keepout_rings.jpg)

---

## 快速开始与常用命令（Python 3.12 + `uv`）

```powershell
# 1. 创建独立 Python 3.12 虚拟环境并安装
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"

# 2. 运行全量自动化测试（离线零依赖 68 项；设置 MECHEDA_RUN_LIVE_CLI=1 可同时验证真机 CLI）
.venv\Scripts\pytest.exe -v

# 3. 一键复现任意工程案例（生成 STL/STEP + SVG 工程图 + report.md；无桌面 CLI 时可加 --skip-cli-verify）
.venv\Scripts\mecheda.exe run-case examples/case2_power_thermal/case.yaml --out-dir out/case2_power_thermal

# 4. 多工艺 4 维 Pareto 探索（可选 --verify-cad 逐项跑全 B-rep 29 规则实测）
.venv\Scripts\mecheda.exe explore out/case2_power_thermal/board_features.json --override examples/case2_power_thermal/case_override.yaml --out out/pareto.json --markdown out/pareto.md

# 5. 真机 lceda-pro 导出精细 PCBA STEP 并装入外壳装配体（可选）
.venv\Scripts\mecheda.exe extract examples/case1_compact_mcu/project/compact_mcu.eprj3 --out out/bf.json --live-cli --export-step out/pcba_live.step
.venv\Scripts\mecheda.exe build-cad out/bf.json out/case1_compact_mcu/shell_spec.json --out-dir out/cad_live --pcba-step out/pcba_live.step
```

---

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
│   ├── 05_polish_execution_plan.md # 阶段二深度打磨施工蓝图（P9.1–P9.4）
│   ├── constraints_v1.json         # 29 条可机算工程规则与 4 套工艺配置（含 HDT / 成本指数）
│   ├── evidence/                   # 三大案例真机 committed 报告 + 自动 SVG 工程图 + 异常拦截集
│   ├── references/                 # 官方资料事实核对索引（大文件已 .gitignore）
│   └── schemas/                    # 冻结 JSON Schema（board_features / shell_spec / rule_check_report）
├── examples/                       # 三大完整多文档真实 .eprj3 工程案例（case.yaml + .eprj3）
├── scripts/                        # 真板 .eprj3 生成器与 MCP stdio 自检脚本
├── src/                            # 映射为 Python 包 `mecheda`
│   ├── errors.py                   # 8 类 ERR_* + 2 类 WARN_* 标准错误码与诊断结构
│   ├── cli.py                      # 离线确定性 CLI 入口（含 --live-cli / --pcba-step / explore）
│   ├── runner.py                   # run-case 一键案例流水线、SVG 工程图与验收报告生成
│   ├── eda/                        # .eprj3 多文档提取、真机 STEP 融合、事务化分层回写与 CLI 封装
│   ├── cad/                        # build123d 工业级壳体、STL/STEP 导出、2-流形干涉校验与 SVG 工程制图
│   ├── solver/                     # 分基准公差链、动态面积热阻网络、4 维 Pareto 探索器与规则门禁
│   └── mcp/                        # 标准 8 工具 MCP Server（MCPServer 2.x，stdio）
└── tests/                          # 单元/集成/几何精修/Pareto/真板/SVG/异常语料/MCP 全量测试集
```
