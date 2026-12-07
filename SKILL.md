---
name: mecheda-sync
description: >
  EasyEDA Pro (.eprj3 / lceda-pro CLI) and build123d board-enclosure
  electro-mechanical-thermal co-design skill. Use when extracting PCB features
  from .eprj3, solving tolerance stackup / thermal constraints across
  manufacturing processes, generating 3D-printable single-part STL shells and
  assembly STEP files, verifying 0.00 mm^3 3D interference, or safely writing
  constraints back to .eprj3 with native DRC verification.
---

# MechEDA-Sync Skill（对齐嘉立创 `easyeda-*-skill` 四段式契约）

> **核心铁律（零幻觉）**：大模型只负责需求解析、调用确定性工具、对照 `rule_id` 解释结果与方案权衡。**严禁口算尺寸累加、平方根（RSS）、干涉体积或热阻数值。**

## 1. 输入（Inputs）

- **必选输入**：
  - 嘉立创 EDA 专业版工程文件（`.eprj3`）
  - 目标制造工艺档位（`3d_print_resin` | `3d_print_nylon` | `cnc_alu` | `injection_mold`，默认 `3d_print_resin`）
- **可选输入**：
  - 结构/热设计目标指令（如：标准防护 / 极限缩体 `-20%` / 功率散热耦合 / 车载法兰安装）
  - 轻量覆盖配置 `case_override.yaml`（用于显式覆盖歧义连接器 `access_face`、忽略板内调试排针或切换定位基准模式）
  - 显式降级/授权开关：`--envelope-box`（局部缺口板外接盒包络建模）、`--allow-ripup`（已布线板 Level 2 局部拆线授权）

## 2. EDA 与机电热协同操作（Operations）

按确定性流水线顺序调用离线 CLI（或对应 MCP 工具）：

1. **特征提取**：`mecheda extract <project.eprj3> --out board_features.json`
   - 调用 `lceda-pro` 无头会话读取板框、安装孔、多源 3D 包围盒（`step_bbox` / `property` / `transform_size_z` / `title_regex` / `estimated`）、连接器与布线状态。
2. **约束求解**：`mecheda solve board_features.json --process <process> --out shell_spec.json`
   - 加载 `docs/constraints_v1.json` 与 `docs/04_sw_preferences.md` 默认预设，计算分基准公差链（Worst-Case & RSS）、壁厚/止口/螺丝柱参数、热阻网络与 Pareto 方案。
3. **参数化建模与导出**：`mecheda build-cad board_features.json shell_spec.json --out-dir <dir>`
   - 由 `build123d`（OpenCASCADE）以 `pcb_bbox_center + pcb_bottom_face_z0` 坐标系生成壳体，分别导出单件 `upper_shell.stl`、`lower_shell.stl` 及装配体 `assembly_check.step`。
4. **三维干涉与自洽校验**：`mecheda verify <dir>/assembly_check.step board_features.json shell_spec.json --out rule_check_report.json`
   - 计算精确三维布尔干涉体积并核对 `E09` 三方自洽。
5. **安全分层回写与原生 DRC**：`mecheda writeback <project.eprj3> shell_spec.json --level <1|2>`
   - Level 1：板框、安装孔、限高区、GND 散热过孔（零 DRC 风险）；
   - Level 2：仅未布线板直接移动器件，已布线板必须显式 `--allow-ripup` 才允许局部拆线平移；回写后强制执行 `format validate` 与 `pcb_Drc.checkDetailed()`。

## 3. 输出（Outputs）

- `board_features.json`（符合 `docs/schemas/board_features.schema.json`）
- `shell_spec.json`（工艺参数、公差堆叠与开孔/紧固规格）
- `rule_check_report.json`（按 `rule_id` 逐条输出 `pass | fail | undetermined | na` 与证据链）
- `upper_shell.stl` & `lower_shell.stl`（嘉立创 3D 打印下单级单文件单模型）
- `assembly_check.step`（可供 SolidWorks 第三方权威复核的居中对齐装配体）

## 4. 验收方法与异常拦截契约（Verification & Error Handling）

- **硬验收指标**：
  1. `lceda-pro` 原生 DRC 错误数 `== 0`；
  2. `build123d`（及可选 SolidWorks）三维布尔干涉体积 `== 0.00 mm³`；
  3. 报告数值满足 `E09` 三方自洽，且 3D 打印导出满足 `A17` 单文件单实体规范。
- **支持边界与标准异常码**（遇到以下场景必须按标准码拦截并反馈，严禁硬算崩溃）：
  - `ERR_INVALID_OR_MISSING_OUTLINE`：缺失闭合板框或 `.eprj3` 结构校验失败；
  - `ERR_UNSUPPORTED_BOARD_GEOMETRY`：FPC、多板、斜边侧出接口或严重凹多边形（可提示 `--envelope-box` 降级条件）；
  - `ERR_ROUTED_BOARD_UNSAFE_MOVE`：已布线板未授权 `--allow-ripup` 时请求平移器件；
  - `ERR_PROCESS_CONSTRAINT_BLOCKER`：触发 `blocker` 级工艺红线（如光敏树脂强制卡扣超 `A19`、壁厚跌破 `A01/A02`、多体合单 STL 违背 `A17`）；
  - `ERR_LCEDA_CLI_UNAVAILABLE`：`lceda-pro` 未就绪或无头会话超时，引导运行 `lceda-pro doctor`；
  - `WARN_HEIGHT_FALLBACK_ESTIMATED` / `WARN_AMBIGUOUS_CONNECTOR`：非阻断降级告警，强制保留安全净空或提示通过 `case_override.yaml` 确认。
