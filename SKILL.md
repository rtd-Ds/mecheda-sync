---
name: mecheda-sync
description: >
  Deterministic EasyEDA Pro (.eprj3 / lceda-pro CLI) and build123d (OpenCASCADE)
  board-enclosure electro-mechanical-thermal co-design skill for orthogonal rigid
  single-board PCBs. Covers feature extraction, datum-aware tolerance stackup and
  thermal-network solving, process-specific CAD export (single-solid STL for 3D
  printing; B-rep STEP for CNC/injection molding), exact B-rep 3D interference
  verification, and transactional Level 1/2 .eprj3 writeback with DRC diffing.
---

# MechEDA-Sync Skill（v1.0 契约 · 对齐嘉立创 `easyeda-*-skill` 四段式规范）

> **零幻觉铁律**：大模型仅负责自然语言意图解析、调用确定性工具、依据 `rule_id` 解释结果与权衡多方案。**严禁模型心算尺寸累加、平方根（RSS）、三维干涉体积、热阻或公差边界。**  
> **全链路标准单位**：`mm`、`deg`、`°C`、`W`、`K/W`、`A`（禁止 `mil` 与 `mm` 混用）。

---

## 0. 适用边界与可量化拒绝判据（Scope & Non-Goals）

| 类别 | 明确边界与可执行判定条件 | 处理方式 |
| :--- | :--- | :--- |
| **完全支持域（默认）** | 单块刚性板（`board_count == 1` 且非 FPC）、外轮廓为正交矩形或圆角矩形（所有直线边与 X/Y 轴夹角偏差 `<= 1.0°`，无凹槽穿透侧壁）、外部接口位于正交六向（`north/+Y`、`south/-Y`、`east/+X`、`west/-X`、`top/+Z`、`bottom/-Z`）、上下两半对合壳（`upper_shell` + `lower_shell`） | 全链路确定性建模与完整验收 |
| **包络降级域（显式开启）** | 刚性单板含局部小缺口或切角（凹面积占最小外接矩形面积 `<= 15%` 且斜边/凹边上无侧出连接器） | 须在 `extract` 阶段显式传 `--envelope-box`；强制采用最小正交外接盒 + 板内螺丝柱定位（禁用板边卡槽模式 C），结果状态标为 `passed_with_warnings` |
| **显式拒绝域（Non-Goals）** | 任一条件命中即拒：① `board_count > 1` 或多板堆叠；② FPC/软硬结合板；③ 存在法向偏离正交轴 `> 1.0°` 的斜边/圆弧边侧出接口；④ 凹面积 `> 15%` 或未开 `--envelope-box` 的非正交凹多边形；⑤ 单壳/开放框架/多腔体/自由曲面外观；⑥ CNC CAM 刀路、注塑模流与顶出机构设计、三维 CFD 流体仿真 | 立即以 `ERR_UNSUPPORTED_BOARD_GEOMETRY`（退出码 `11`）阻断，严禁硬算导致 OpenCASCADE Offset 自交崩溃 |

---

## 1. 输入契约（Inputs）

### 1.1 必选与可选参数
- **必选**：
  1. 嘉立创 EDA 专业版工程文件（`.eprj3`）
  2. 目标制造工艺 `--process`：`3d_print_resin`（默认）| `3d_print_nylon` | `cnc_alu` | `injection_mold`
- **可选**：
  1. 量化设计目标预设 `--goal`（默认 `standard`）：
     - `standard`：默认防护壁厚（树脂 `2.0 mm` / 尼龙 `1.8 mm` / 铝 `1.5 mm` / 注塑 `2.0 mm`）、标准间隙（`XY 0.45 mm`、`Z 0.90 mm`）、Worst-Case 开孔公差；
     - `compact`：极限缩体目标——外壳外包络体积相对 `standard` 缩减 `>= 20%`（允许壁厚退让至工艺可退让下限、间隙收敛至 `XY 0.30 mm / Z 0.50 mm`、同时输出 Worst-Case 与 RSS 开孔参考），但**严禁突破 `A01/A02/C01/C04` 硬红线**，冲突时返回 `ERR_NO_FEASIBLE_SOLUTION`；
     - `thermal_coupled`：激活热阻网络（`D01`–`D04`）与导热垫/散热格栅/GND 过孔耦合求解；
     - `flange_mount`：在外壳外侧生成带安装孔的外延法兰耳并校验安装孔距与干涉。
  2. 物理与歧义覆盖文件 `--override case_override.yaml`（严格白名单校验，遇到未知键立即报 `ERR_SCHEMA_VALIDATION_FAILED`，且全部覆盖项写入 `rule_check_report.json` 审计段）：

```yaml
# case_override.yaml 最小合法契约（未知键一律拒绝）
schema_version: "1.0"
datum_mode: "screw_clearance_hole"     # screw_clearance_hole | locating_pin | board_edge_slot
thermal:                               # 仅 thermal_coupled 或显式热校验时必填/覆盖默认
  ambient_temp_c: 25.0                 # 默认 25.0 °C
  max_junction_temp_c: 105.0           # 默认 105.0 °C
  tim_conductivity_w_mk: 3.0           # 导热垫导热系数 (W/(m·K))
  tim_free_thickness_mm: 1.5           # D03 分母自由厚度 t_free (> 0)
  power_sources:                       # 覆盖或补充 .eprj3 中缺失的热源功耗
    - designator: "U1"
      power_w: 2.5
      r_jc_k_w: 3.2
connectors:                            # 解决 WARN_AMBIGUOUS_CONNECTOR 歧义
  - designator: "H1"
    action: "ignore"                   # cutout | ignore
  - designator: "J2"
    action: "cutout"
    access_face: "east"                # north | south | east | west | top | bottom
```

### 1.2 多源 3D 高度解析优先级（`extract` 确定性规则）
器件 `bbox_3d_mm` 严格按以下单一优先级择优，禁止不同机器随意漂移：
`step_bbox`（1，最高权威） > `property`（2，器件属性显式高度） > `transform_size_z`（3） > `title_regex`（4） > `estimated`（5，兜底估算）。  
只要任意参与关键净空校核的器件落入 `estimated`，必须写入 `WARN_HEIGHT_FALLBACK_ESTIMATED`，强制将该器件顶部净空抬升至 `C04 >= 0.80 mm`，并将关联紧耦合规则标为 `undetermined`（**最终报告不可标记为完全 `passed`**）。

---

## 2. 确定性流水线操作与参数归属（CLI ↔ MCP 映射）

> **实现进度声明**：当前处于 **P9.4（工业级 3D 精修 + 动态热模型/4 维 Pareto 探索器 + 三大真板 `.eprj3` 真机 DRC `0 → 0` `committed` + `--live-cli/--pcba-step` 真机 STEP 衔接 + 自动矢量 SVG 工程制图均已落地）**。`extract / solve / explore / build-cad / verify / writeback / doctor / run-case` 离线 CLI 与 **8 个**标准 MCP 工具（`src/mcp/server.py`，基于官方 MCP Python SDK 2.x `MCPServer`，stdio 传输）均已实现并通过全量自动化测试。
>
> **启动 MCP Server**：`mecheda-mcp`（或 `mecheda mcp` / `python -m mecheda.mcp.server`）。宿主配置示例见 [`docs/mcp_config.example.json`](docs/mcp_config.example.json)。
>
> **与官方 `lceda-pro --mcp` 的分工**：`lceda-pro --mcp` 负责原理图/PCB 的实时编辑与原生 DRC；`mecheda-sync` 只负责机电热确定性计算（公差链、热阻网络、3D 干涉、外壳建模与安全回写）。两者可同时挂载到同一 Agent 宿主，互不包装。所有 MCP 工具失败时返回 `{"ok": false, "error": {"code": "ERR_*", ...}}` 结构化错误，不抛出异常。

| 阶段 | 离线确定性 CLI 命令（含开关归属） | MCP 工具名 | 核心职责 |
| :--- | :--- | :--- | :--- |
| 1. 提取 | `mecheda extract <proj.eprj3> --out board_features.json [--envelope-box] [--override case_override.yaml] [--live-cli] [--export-step <pcba.step>] [--json]` | `mecheda_extract` | 离线解析多文档 `.epcb2` 或经 `--live-cli` 联动本机 `lceda-pro` 提取实时器件属性、初始 DRC 与 3D STEP 包围盒（升级 `height_source="step_bbox"`）；将 `geometry_mode` 与 `.eprj3` SHA-256 写入 `board_features.json` |
| 2. 求解 | `mecheda solve board_features.json --process <proc> [--goal <goal>] [--override case_override.yaml] --out shell_spec.json [--json]` | `mecheda_solve` | 加载 `docs/constraints_v1.json` 与 `docs/04_sw_preferences.md`，确定性计算分基准公差链（Worst-Case & RSS，`delta_float` 永不入根号）、热阻网络（含 `mm -> m` 换算）与工艺门禁 |
| 3. 建模 | `mecheda build-cad board_features.json shell_spec.json --out-dir <dir> [--pcba-step <pcba.step>] [--json]` | `mecheda_build_cad` | 以 `pcb_bbox_center + pcb_bottom_face_z0` 坐标系由 `build123d` 生成壳体并输出工艺匹配交付物与 `run_manifest.json`（含 SHA-256）；可选 `--pcba-step` 将真机导出 PCBA STEP 自动居中对齐装入 `assembly_check.step` |
| 4. 校验 | `mecheda verify <dir>/run_manifest.json board_features.json shell_spec.json --out rule_check_report.json [--json]` | `mecheda_verify` | 校验产物 SHA-256 血缘一致，计算精确 B-rep 三维布尔干涉体积、STL 单实体水密检查（`A17`）与三方自洽校验（`E09`） |
| 5. 回写 | `mecheda writeback <proj.eprj3> shell_spec.json --level <1\|2> [--allow-ripup] [--moves <json>] [--skip-cli-verify] [--json]` | `mecheda_writeback` | 校验 `shell_spec` 与工程血缘一致 → 非破坏性备份（首次 `.bak`、后续带时间戳）→ Level 1 写 `REGION` + 数值 `HEIGHT RULE` + `RULE_SELECTOR` + 螺丝柱防压碎禁布环 + 导热凸台局部限高，Level 2 执行器件迁移与局部拆线 → 校验 `format validate` + `drc_before/after` 差分（`--skip-cli-verify` 仅作离线盘面模式且状态标 `committed_unverified`） |
| 0. 诊断 | `mecheda doctor [--json]` | `mecheda_doctor` | 检查 Python、build123d/OCP、`lceda-pro` 版本与就绪状态 |
| 6. 一键案例 | `mecheda run-case examples/<case>/case.yaml --out-dir <dir> [--evidence-dir <dir>] [--skip-cli-verify] [--json]` | `mecheda_run_case` | 按 `case.yaml` 串联 1–5 全流程（含 Level 2 迁移后重提取重求解闭环），自动产出 `report.md`、`case_summary.json` 及 2 张纯矢量工程图 `assets/{enclosure_orthographic_section,tolerance_and_pareto}.svg` |
| 7. 多方案探索 | `mecheda explore board_features.json --out pareto_report.json [--override case_override.yaml] [--markdown pareto.md] [--verify-cad] [--json]` | `mecheda_explore_pareto` | 遍历 4 工艺 × 目标档位，输出确定性 AI 否决修正台账（`veto_log`）与 4 维 Pareto 非支配前沿（体积/结温/公差/成本；默认快速解析筛选，`--verify-cad` 开启全量 B-rep 建模与 29 条规则实测） |

---

## 3. 输出产物与工艺交付矩阵（Outputs）

### 3.1 结构化 JSON 产物
1. `board_features.json`：**已冻结** Draft 2020-12 Schema（`docs/schemas/board_features.schema.json`，`schema_version: "1.0.0"`）。
2. `shell_spec.json`：**已冻结** Draft 2020-12 Schema（`docs/schemas/shell_spec.schema.json`，`schema_version: "1.0.0"`）：包含工艺档位、定位基准、壁厚/止口/螺丝柱/开孔/法兰/散热格栅参数、Worst-Case & RSS 数值（含 `threshold_mm`/`gap_mm`/`verdict`）及 `source_board_sha256`。
3. `rule_check_report.json`：**已冻结** Draft 2020-12 Schema（`docs/schemas/rule_check_report.schema.json`，`schema_version: "1.0.0"`）：按 `constraints_v1.json` 全量输出全部 **29 条 `rule_id`** 的 `verdict (pass | fail | undetermined | na)`、`measured`、`threshold`、`unit`（白名单枚举）、`gap`、`evidence`，以及顶层 `overall_status`、覆盖审计记录与工具版本快照。
4. `run_manifest.json`：记录输入 `.eprj3`、各 JSON、STL 与 STEP 文件的 SHA-256、`constraints_v1.json` 版本、`build123d` / `OCP` / `lceda-pro` 版本及网格离散参数，保证全部产物同源可追溯。

### 3.2 按工艺区分的 CAD 交付物（禁止不同工艺混用单一 STL）
| 制造工艺 | 主制造交付物 | 装配与权威复核文件 | 工艺专属规则与限制 |
| :--- | :--- | :--- | :--- |
| `3d_print_resin` / `3d_print_nylon` | 单件 `upper_shell.stl` + `lower_shell.stl`（单文件单实体 `len(solids)==1`、水密流形；离散参数 `linear_deflection=0.02 mm`、`angular_deflection=0.1 rad`） | `assembly_check.step`（B-rep） | 激活 `A02`/`A17`/`C02`；树脂默认禁用卡扣（`A19`），改用自攻螺丝柱 |
| `cnc_alu` | **B-rep `upper_shell.step` + `lower_shell.step`**（加工件以 B-rep STEP 交付，不以 STL 交付） | `assembly_check.step`（B-rep） | 激活 `A18` 内腔垂直角半径 `>= 1.0 mm`、机丝底孔切换；**不含 CAM 刀路与夹具设计** |
| `injection_mold` | **B-rep `upper_shell.step` + `lower_shell.step`** | `assembly_check.step`（B-rep） | 激活 `A01`（壁厚 `1.2–3.5 mm`）、`A04/A05`（拔模角）、`A15`（倒扣）、`A20`（单一脱模方向）；**不含收缩率补偿、模流与顶出机构设计** |

---

## 4. 验收判据与机器可读失败契约（Verification & Error Contract）

### 4.1 可独立复算的硬验收标准
1. **三维零干涉判据**：在 `assembly_check.step` 的精确 OpenCASCADE B-rep 几何上执行两两布尔求交，要求 **`interference_volume_mm3 <= 1e-6`**（明确数学容差，非格式化显示四舍五入）。SolidWorks 第三方复核须使用 mm 单位导入同一 SHA-256 的 `assembly_check.step` 执行干涉检查。
2. **单件 STL 校验（`A17`）**：仅适用于 3D 打印工艺，要求每个 `.stl` 对应单实体（`len(solids) == 1`）、闭合水密且与同批次 `run_manifest.json` 中 B-rep 体积偏差 `<= 0.5%`。
3. **`E09` 三方自洽校验**：核对 ① `board_features.json`、② `shell_spec.json`、③ `assembly_check.step` 实际 B-rep 包围盒与特征尺寸（可比字段清单：`board_width`、`board_height`、`board_thickness`、`max_comp_z`、`mounting_hole_pitch`），三者偏差必须 `<= 0.01 mm`（`abs_tol`，兼容 `.eprj3` 坐标导出舍入）。
4. **回写安全性证明（Level 1 / Level 2）**：回写必须保留 `.eprj3.bak` 备份、产出变更对象清单，并满足 `drc_after.errors == 0` 且 `drc_after.errors - drc_before.errors <= 0`（明确声明：DRC 差分零新增用于保证布局布线规则合规，不替代电路原理与功能测试）。
5. **降级验收门禁**：若本次运行触发 `--envelope-box`、`WARN_HEIGHT_FALLBACK_ESTIMATED` 或未消歧的 `WARN_AMBIGUOUS_CONNECTOR`，即使几何布尔零干涉，顶层结论最高只能为 **`passed_with_warnings`**，不得冒充完整实测 `passed`。

### 4.2 机器可读异常退出码与 JSON 错误格式（`src/errors.py`）
任何阻断失败在 `--json` 模式下向 `stderr` 输出统一 JSON：
`{"code": "<ERR_*>", "severity": "error", "message": "...", "details": {...}, "remediation": "...", "exit_code": <int>, "retryable": <bool>}`，且保证**非零退出时不留半截损坏产物**（写前暂存、成功原子落盘）。

| 错误码 | 退出码 | 可重试 | 触发条件 |
| :--- | :---: | :---: | :--- |
| `ERR_INVALID_OR_MISSING_OUTLINE` | `10` | `false` | 缺失闭合板框（layer 11）或 `.eprj3` 结构损坏 |
| `ERR_UNSUPPORTED_BOARD_GEOMETRY` | `11` | `false` | 命中第 0 节拒绝域（FPC、多板、斜边侧出接口、未开 `--envelope-box` 的凹板） |
| `ERR_ROUTED_BOARD_UNSAFE_MOVE` | `12` | `false` | 已布线板请求无 `--allow-ripup` 的 Level 2 器件平移 |
| `ERR_PROCESS_CONSTRAINT_BLOCKER` | `13` | `false` | 触发 `blocker` 级工艺红线（如树脂卡扣超 `A19`、壁厚跌破 `A01/A02`、多体合单 STL） |
| `ERR_LCEDA_CLI_UNAVAILABLE` | `14` | `true` | `lceda-pro` 未就绪、无头会话超时或异常退出 |
| `ERR_SCHEMA_VALIDATION_FAILED` | `15` | `false` | 输入 JSON/YAML 违反 Schema、版本不匹配或 `case_override.yaml` 含未知键 |
| `ERR_NO_FEASIBLE_SOLUTION` | `16` | `false` | 目标预设与硬约束无可行解（如 `compact -20%` 与 `A02/C04` 冲突） |
| `ERR_CAD_EXPORT_FAILED` | `17` | `true` | OpenCASCADE 建模自交、非流形检查失败或磁盘导出中断 |
