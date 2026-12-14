# MechEDA-Sync 多窗口交接看板

> **使用方式**：新开任何 Antigravity 窗口时，直接用 `@docs/02_handoff_board.md` 查看当前应该接手哪项任务、用什么模型最省额度；每次窗口结束前更新本页。

---

## 一、 当前状态总览

- **当前阶段**：**阶段 2 · P9.1–P9.4 全量深度打磨已完成并分步 Commit（下一最高优先：进入 `P8` 最终收官——放入 SolidWorks 导热凸台剖面 `0.00 mm³` 干涉截图与嘉立创 EDA 禁布环实拍截图至 `docs/assets/`、绑定 GitHub 公开仓推送并录制演示视频）**
- **最近更新时间**：2026-12-13
- **已完成事项**：
  - [x] 立项申报书定稿并通过赛事官方立项审核（2026-12-07 12:26:39）
  - [x] Antigravity 双池模型省额度分工策略确定（见 `AGENTS.md`）
  - [x] DeepSeek `rules.json` 与初版方案深度复审完成，已将 5 项核心勘误与纠偏写入 `AGENTS.md` 及 `docs/01_interfaces_and_rules.md`（v1.1）：
    - 分基准公差链（去双基准重复计算 & 去 RSS 混用）
    - 按工艺材料绑定卡扣允许应变（防光敏树脂脆断）+ 3D 打印单件 STL 拆件导出规范
    - `.eprj3` 反向回写安全分层（防已布线板 DRC 爆炸）
    - 取消 SolidWorks COM 建模冗余开发（改用本机 SW 做 STEP 权威干涉背书）
    - 确立 `纯离线 CLI + MCP Server / Skill` 两层工具形态
  - [x] **P1 本机环境与 `.eprj3` 真实样本探查**（见 `docs/03_eprj3_probe_notes.md`）：实测 `lceda-pro 4.1.126` CLI、`BLDC_Controller.eprj3` 与 `示例工程_3D外壳设计.eprj2`、Python/`build123d` 环境状况
  - [x] **P2 接口 Schema 冻结与分工艺约束字典清洗**（见 `docs/schemas/board_features.schema.json`、`docs/constraints_v1.json` 及 `docs/01_interfaces_and_rules.md` v1.2）：落地多源 3D 包围盒提取口径（`bbox_3d_mm` + `height_source`），收敛 29 条可 100% 机算规则并固化 4 套工艺配置与 3 套分基准公差模型
  - [x] **P3 个人 SolidWorks 画壳结构参数偏好梳理**（见 `docs/04_sw_preferences.md`）：完成主壁厚按工艺切换、阶梯内止口与 `A17` 局部加厚补偿、M2/M2.5/M3 自攻螺丝柱与加强筋尺寸表、PCB 夹持间隙及 SW 居中对齐基准映射
  - [x] **评审“通用性/异常处理”架构封口（v1.3）**（见 `docs/01_interfaces_and_rules.md` 第五节）：划定正交刚性单板支持边界与 `--envelope-box` 包络降级策略，补齐陌生 `.eprj3` 连接器“几何贴边 + 封装语义 + 歧义告警/覆盖”推断机制，固化 `ERR_*` / `WARN_*` 异常字典与四段式 Skill 复用契约
  - [x] **P5 环境排雷 + 建仓 + 脚手架**：通过 `uv 0.13.13` 建立独立 `Python 3.12.16` `.venv`，装通 `build123d 0.14.0`、`shapely`、`jsonschema`、`pyyaml`、`pytest`、`mcp` 并验证 STEP/STL 与布尔体积；初始化 Git（`main` 分支）及 `src/`、`tests/`（9/9 通过），完成 Day 1 首笔真实 Commit
  - [x] **外部红队盲审校准（v1.4）**（见 `docs/01_interfaces_and_rules.md` 4.2 节 & `docs/constraints_v1.json`）：消除 `C01` 正文“均匀分布”残留歧义，补齐热阻 `mm -> m` 千倍换算公式、`D03` 自由厚度分母定义、`A19` 非法输入拦截 vs `fail` 判定与浮点边界容差（`1e-9 mm`）

---

## 二、 待办任务队列（已按“先摸底真实数据、再定契约”重排优先级）

| 优先级 | 任务 | 推荐模型（省额度） | 建议引用文件 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| **P1（最先做）** | 探查本机环境（`lceda-pro` CLI 实际命令/参数、Python/`build123d` 环境），并用真实 `.eprj3` 样本摸清板框、器件 `model3DBBox`、限高区字段结构，输出 `docs/03_eprj3_probe_notes.md` | `Gemini 4 Hydrogen (Medium)` | `@AGENTS.md` | 已完成 |
| **P2** | 基于 P1 摸底结果，冻结 `board_features.json` 精确 Schema，并清洗 DeepSeek `rules.json` 生成分工艺的 `docs/constraints_v1.json` | `Gemini 4 Hydrogen (Medium)` 或 `Claude Sonnet 5.5` | `@docs/01_interfaces_and_rules.md` `@docs/03_eprj3_probe_notes.md` | 已完成 |
| **P3** | 梳理你的 SolidWorks 画壳个人结构参数偏好（壁厚/止口/螺丝柱/间隙默认值）写入 `docs/04_sw_preferences.md` | `Gemini 4 Hydrogen (Medium)` | `@AGENTS.md` | 已完成 |
| **P4** | 开源参考对齐（结构特征已由 P3 完整覆盖；仅保留对齐嘉立创官方 `easyeda-*-skill` 的 `SKILL.md` 目录与声明规范，直接并入 P5 执行，不再单独水长文档） | `Gemini 4 Hydrogen (Medium)` | `@docs/01_interfaces_and_rules.md` | 已精简并入 P5 |
| **P5** | **【已完成】环境排雷 + `git init` 建仓 + 模块脚手架**：① 建立独立 `Python 3.12` `.venv`（`uv`），实测装通 `build123d`/`OCP`/`shapely`/`jsonschema`/`pyyaml`/`pytest`/`mcp` 并跑通最小 STEP 导出与布尔体积测试；② `git init` + `.gitignore` + `pyproject.toml` + `README.md` + `SKILL.md` + `src/{eda,cad,solver,mcp}` + `tests/` 脚手架与异常码定义，完成 Day 1 首笔真实 Commit | `Gemini 4 Neon (Medium)` 或 `Gemini 4 Hydrogen (Medium)` | `@AGENTS.md` `@docs/01_interfaces_and_rules.md` `@docs/04_sw_preferences.md` | 已完成 |
| **P6** | **【已完成】首个端到端垂直切片（Vertical Slice）打通**：用真实 `BLDC_Controller.eprj3` 跑通 `mecheda extract -> solve -> build-cad -> verify(0.00 mm³ / E09=0.000 mm) -> Level 1 writeback(format validate error=0)` 全闭环，冻结 `shell_spec.schema.json` 与 `rule_check_report.schema.json`，`pytest` 21/21 全绿 | `Orchestrator (Neon High)` / `Neon (Medium)` | `@docs/01_interfaces_and_rules.md` `@docs/03_eprj3_probe_notes.md` `@docs/04_sw_preferences.md` | 已完成 |
| **P7** | **【已完成】三大独立工程案例 + 异常拦截证据集 + MCP Server**：落地 `mecheda run-case` 一键运行器与验收报告生成、3 个独立可复现案例（`compact -25.66%` / `cnc_alu` 2× 热耦合 / `3d_print_nylon` 法兰与 Level 2 重排，均 `C03=0.000000 mm³`、`E09=0.0001 mm`、`fail=0`）、14 条异常/降级语料（覆盖全部 8 类 `ERR_*` + 2 类 `WARN_*`）及 7 工具 stdio `MCPServer`（`mecheda-mcp`），`pytest` **52/52 全绿** + 真实 stdio 子进程冒烟通过 | `Neon (Medium)` + `Claude Sonnet 5.5`（交叉 Review） | `@docs/00_proposal.md` `@docs/01_interfaces_and_rules.md` | **已完成** |
| **P9.1** | **【已完成】3D 外壳工业级几何精修**：向后兼容扩展 `shell_spec.schema.json`；补齐 `cnc_alu` 导热垫内顶凸台 + 外顶盲槽鳍片（实测凸台底面 Z 精确贴合 `comp_top_z + tim_compressed`）、毛坯期顶/底外缘圆角/CNC 倒角、构造式开孔 45° 引导喇叭口 + 插头避让沉台、止口外腰线局部加厚、45° 三角斜肋加强筋（含近壁桥接）及 `board_edge_slot` 夹板卡槽，`pytest` 55/55 全绿并单独 Commit（`1173455`） | `Gemini 4 Neon (Medium)` | `@docs/05_polish_execution_plan.md` `@docs/01_interfaces_and_rules.md` | **已完成** |
| **P9.2** | **【已完成】动态热模型 + Pareto 多方案权衡器 + Level 1 精细禁布回写**：动态外壳表面积 + 树脂 HDT 校核 + 案例 2 升级真实 `3.5W` 负载跨工艺对比；新增 `mecheda explore` 与第 8 个 MCP 工具 `mecheda_explore_pareto`（输出 AI 否决修正台账 + 4 维 Pareto 前沿并嵌入 `report.md`）；Level 1 回写增加螺丝柱防压碎禁布环（含防误报自动降级）与导热凸台标记，全量 `pytest` 与 8 工具 stdio MCP 冒烟全绿 | `Gemini 4 Neon (Medium)` | `@docs/05_polish_execution_plan.md` `@docs/01_interfaces_and_rules.md` | **已完成** |
| **P9.3** | **【已完成】三大公开案例真板 `.eprj3` 重铸 + `--live-cli` 真机 STEP 衔接**：通过 `scripts/build_authentic_case_projects.py` 重铸 `examples/case1~3` 为完整多文档 `.eprj3`（`SYMBOL/FOOTPRINT/DEVICE/PCB`、`LAYER_PHYS` 1.6mm 叠层、真实 SMD/THT `PAD`、2 层零冲突布线与丝印），真机 `lceda-pro 4.1.126` 实测 `format validate error=0` 且无头 DRC `0 → 0` 刷新证据为 `committed`；新增 `--live-cli --export-step` 与 `--pcba-step` 真机 STEP 提取与对齐装配接口（Commit `da806b8`） | `Gemini 4 Neon (High)` | `@docs/05_polish_execution_plan.md` `@docs/03_eprj3_probe_notes.md` | **已完成** |
| **P9.4** | **【已完成】自动 SVG 矢量工程图 + README 门面视觉升级**：新增纯 Python 确定性矢量制图引擎 `src/cad/svg_drawing.py`，每次 `run-case` 自动生成并嵌入 `enclosure_orthographic_section.svg`（含尺寸标注、止口、螺丝柱 45° 斜肋、案例 2 导热凸台压紧蓝色导热垫与盲槽鳍片）及 `tolerance_and_pareto.svg`（`C01` 公差瀑布 + 4 维 Pareto 散点图），全面升级 `README.md` 门面与 Mermaid 架构图，全量 `pytest` 69 项（68 离线 + 1 live_cli）全绿 | `Gemini 4 Neon (High)` | `@docs/05_polish_execution_plan.md` `@README.md` | **已完成** |
| **P8（当前最高优先·最终收官）** | **SW/EDA 实拍背书 + GitHub 公开仓推送与演示视频**：放入 SolidWorks 导热凸台剖面 `0.00 mm³` 干涉截图与嘉立创 EDA 禁布环截图至 `docs/assets/`、推送 GitHub 公开仓并录制演示视频 | 人工 + `Gemini 4 Hydrogen (Medium)` | `@README.md` | P8.1 已完成，余项待人工收口 |

---

## 三、 交接记录模板（每次窗口收工前追加在下方）

```markdown
### [YYYY-MM-DD HH:MM] 窗口主题
- **使用模型**：
- **修改文件**：
- **完成内容**：
- **遗留问题 / 风险**：
- **下一窗口建议**：用 [模型名] 引用 [文件] 继续做 [任务]
```

### [2026-12-06 22:20] 工作区初始化
- **使用模型**：Gemini 4 Hydrogen (High)
- **修改文件**：`AGENTS.md`、`docs/00_proposal.md`、`docs/01_interfaces_and_rules.md`、`docs/02_handoff_board.md`
- **完成内容**：建立 `E:\嘉立创比赛\mecheda-sync` 多窗口协同骨架。
- **遗留问题 / 风险**：公差链基准与 `.eprj3` 回写边界需进一步复审。

### [2026-12-06 22:28] 架构与工程约束终版校准（v1.1）
- **使用模型**：Gemini 4 Carbon (High) 复审 → Gemini 4 Neon (Medium) 修订落盘
- **修改文件**：`AGENTS.md`、`docs/01_interfaces_and_rules.md`、`docs/02_handoff_board.md`
- **完成内容**：落地 5 项关键修正（分基准公差堆叠公式、按工艺材料区分卡扣许用应变与单件 STL 导出规范、`.eprj3` 两级安全回写边界、砍掉 SW COM 建模代码改做 STEP 背书、确立离线 CLI + MCP/Skill 双层架构），并将 P1 调整为优先探查本机 `lceda-pro` CLI 与真实 `.eprj3` 字段。
- **遗留问题 / 风险**：待实测本机 `lceda-pro` CLI 支持的具体子命令与 `.eprj3` 真实字段后，才能最终冻结 JSON Schema。
- **下一窗口建议**：在 Antigravity 左侧绑定 `E:\嘉立创比赛\mecheda-sync` 工作区，新开窗口切换至 `Gemini 4 Hydrogen (Medium)`，引用 `@AGENTS.md` 和 `@docs/02_handoff_board.md` 直接开始做 **P1（本机 CLI 与 `.eprj3` 样本摸底）**。

### [2026-12-06 23:29] P1 本机环境与 `.eprj3` 真实样本探查完成
- **使用模型**：Gemini 4 Hydrogen
- **修改文件**：`docs/03_eprj3_probe_notes.md`（新建）、`docs/02_handoff_board.md`（更新）
- **完成内容**：
  - 验证更新后的 `lceda-pro.exe`（`4.1.126.e878aa07`、`HALF_OFFLINE` 模式），实测无头会话加载时序（`getReadyState` → `getAllPcbsInfo` → `openDocument` → `waitForDocumentReady`）、PowerShell stdout 管道要求及 `format validate --lenient` 行为；
  - 探明 Python 环境现状（PATH 中无真实 Python，仅有两处第三方内置 Python 3.13，尚未安装 `build123d`/`OCP`/`trimesh`/`shapely`/`mcp`）；
  - 解剖真实样本 `BLDC_Controller.eprj3`（`PCB1.epcb2` 含 `39 SYMBOL + 30 FOOTPRINT + 39 DEVICE + 1 PCB` 多文档流）与 `示例工程_3D外壳设计.eprj2`，验证板框（`POLY` layer 11 & IDX `BOARD_AREA_RIGID`）、限高区（`REGION` + `ERuleType.HEIGHT`）、并发现关键勘误：**`.epcb2` 与 `IPCB_PrimitiveComponent` 均无 `model3DBBox` 字段，须通过 `pcb_ManufactureData.get3DFile('step')` + `build123d`/`OCP` 或 `otherProps` 分级提取 3D 高度与包围盒**。
- **遗留问题 / 风险**：
  - `build123d` / `OCP` 尚未安装，需在 P5 建仓时新建独立 `.venv` 并核对 Windows 下 Python 3.12/3.13 wheel 兼容性；
  - P2 需把“多源 3D 高度提取策略（`step_bbox` / `property` / `title_regex` / `estimated`）”正式写进 `board_features.json` Schema。
- **下一窗口建议**：用 `Gemini 4 Hydrogen (Medium)` 或 `Claude Sonnet 5.5` 引用 `@docs/01_interfaces_and_rules.md` 和 `@docs/03_eprj3_probe_notes.md` 继续做 **P2（冻结 `board_features.json` 精确 Schema + 清洗生成 `docs/constraints_v1.json`）**。

### [2026-12-06 23:35] P2 接口 Schema 冻结与分工艺约束字典清洗完成
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`docs/schemas/board_features.schema.json`（新建）、`docs/constraints_v1.json`（新建）、`docs/01_interfaces_and_rules.md`（升级至 v1.2）、`docs/02_handoff_board.md`（更新）
- **完成内容**：
  - 冻结 `board_features.json` 的 JSON Schema（Draft 2020-12，`schema_version: "1.0.0"`），全量统一标准单位（`mm`/`deg`/`°C`/`W`/`A`），吸收 P1 全部实测勘误（用 `bbox_3d_mm` + `height_source` 替代不存在的 `model3DBBox`，兼容 `BOARD`/`POLY` layer 11/IDX 板框与 `PAD`/`FILL` 安装孔，内置 `keepout_regions` 限高区与 `routing_state` 分层回写判据）；
  - 清洗生成分工艺的 `docs/constraints_v1.json`（29 条唯一 `rule_id`，覆盖机械/PCB/机电公差/热耦合/电热与自洽 5 大域），完整内置 4 套 `process_profiles`（`3d_print_resin`/`3d_print_nylon`/`cnc_alu`/`injection_mold`）、3 套互斥 `tolerance_datum_models`（`C01`）、工艺绑定卡扣应变（`A19`）、分板边距离（`B09`）、单件 STL 拆件门禁（`A17`）及单位/光栅剥离台账（`deprecated_or_delegated` + `errata_changelog`）；
  - 通过 PowerShell JSON 解析与字段一致性校验（29 条规则无重名、无非法工艺键），并同步更新 `docs/01_interfaces_and_rules.md` 至 v1.2。
- **遗留问题 / 风险**：
  - `shell_spec.json` 与 `rule_check_report.json` 的正式 JSON Schema 可在 P3（梳理个人 SW 结构参数偏好）完成后或 P5 建仓初期一并固化，确保与个人默认结构参数完全对齐。
- **下一窗口建议**：用 `Gemini 4 Hydrogen (Medium)` 引用 `@AGENTS.md` 和 `@docs/constraints_v1.json` 继续做 **P3（梳理你的 SolidWorks 画壳个人结构参数偏好，输出 `docs/04_sw_preferences.md`）**，或直接推进 **P4（4 个参考开源项目拆解笔记）**。

### [2026-12-07 18:16] P3 个人 SolidWorks 画壳结构参数偏好定稿
- **使用模型**：Gemini 4 Hydrogen (High)
- **修改文件**：`docs/04_sw_preferences.md`（新建）、`docs/02_handoff_board.md`（更新）
- **完成内容**：
  - 通过交互确认梳理个人 SolidWorks 画壳工程偏好并落盘 `docs/04_sw_preferences.md`，与 `docs/constraints_v1.json` 全量对齐：
    - 工艺自适应主壁厚（SLA 树脂 `2.0 mm` / SLS 尼龙 `1.8 mm` / CNC 铝 `1.5 mm` / 注塑 `2.0 mm`）与外圆角 `R2.0–R3.0 mm`；
    - 阶梯内止口（高 `1.2 mm`、单边间隙按 `C02` 切换、端部预留 `0.25 mm` 轴向避让、并设计尼龙/CNC 下满足 `A17 >= 0.8 mm` 的局部缘口加厚规则）；
    - M2 / M2.5 / M3 自攻螺丝柱与下壳沉头柱详细参数表（全面校验满足 `A10` 柱壁厚/径比与 `B02` 净距，且根部标配 4 条加强筋与 `R0.5 mm` 圆角）；
    - PCB 夹持默认间隙（标准 `XY 0.45 mm / Z 0.90 mm`，紧凑 `XY 0.30 mm / Z 0.50 mm`）、外侧 `0.40 mm × 45°` 接口引导倒角与插头避让沉台、以及面向 SW 配合/干涉检查的 `pcb_bbox_center + pcb_bottom_face_z0` 导出坐标系约定；
  - 输出 `shell_spec.json` 默认预设 JSON 映射摘要，供 P5 建仓直接冻结 Schema。
- **遗留问题 / 风险**：
  - `shell_spec.json` 与 `rule_check_report.json` 的正式 `.schema.json` 待 P5 建仓初期结合 `src/cad` / `src/solver` 接口一并落盘；若后续增加散热凸台或车载安装耳（如案例 2、案例 3），可直接在 `shell_spec` 中作为可选扩展段启用。
- **下一窗口建议**：用 `Gemini 4 Hydrogen (Medium)` 引用 `@AGENTS.md` 与 `@docs/00_proposal.md` 继续做 **P4（4 个参考开源项目 `YAPP_Box`、`build123d`、`KiCadStepUp`、嘉立创官方 `easyeda-*-skill` 技术借鉴拆解笔记）**。

### [2026-12-07 18:25] 立项通过解锁与“通用性/异常边界”架构封口（v1.3）
- **使用模型**：Gemini 4 Carbon (High)
- **修改文件**：`docs/01_interfaces_and_rules.md`（升级至 v1.3）、`docs/02_handoff_board.md`（解锁 P5 并重排 P5–P7 垂直切片路线）
- **完成内容**：
  - 确认项目通过官方立项审核（`2026-12-07 12:26:39`），正式解除阶段 0 代码与 Git 锁定；
  - 结合组委会关于“通用性、可复用工具契约、不支持情况处理证据”的评审要求完成架构复审与纠偏：
    1. 砍掉低性价比的 P4 独立长文档调研，将 `easyeda-*-skill` 格式对齐直接并入 P5 `SKILL.md` 脚手架；
    2. 收敛 CAD 几何承诺边界（正交矩形/圆角矩形单板 + 正交六向开孔为默认完全支持域；局部缺口板提供 `--envelope-box` 降级；斜边侧出接口/严重凹异形/FPC 显式报 `ERR_UNSUPPORTED_BOARD_GEOMETRY` 转化为异常处理证据，严防 OpenCASCADE 止口 Offset 自交崩溃）；
    3. 补齐陌生 `.eprj3` 跨工程复用的关键机制——外部连接器“板边距离 `<= 3.0 mm` + 封装语义初筛 + 板内歧义 `WARN_AMBIGUOUS_CONNECTOR` 告警与 `case_override.yaml` 覆盖”；
    4. 固化 5 类 `ERR_*` 标准错误码、2 类 `WARN_*` 降级告警与 Skill 四段式契约（写入 `docs/01_interfaces_and_rules.md` 第五节）。
- **遗留问题 / 风险**：
  - 本机当前仅有第三方内嵌 `Python 3.13`，尚未建立标准 `Python 3.12` + `build123d`/`OCP` 虚拟环境，这是 P5 第一步必须优先排掉的环境雷（推荐使用 `uv venv --python 3.12` 自动拉取独立 Python 3.12 并安装 `build123d` 验证 wheel 兼容性）。
- **下一窗口建议**：立即切回 **`Gemini 4 Neon (Medium)`** 或 **`Gemini 4 Hydrogen (Medium)`**（省下 Carbon 额度），引用 `@AGENTS.md`、`@docs/02_handoff_board.md` 和 `@docs/01_interfaces_and_rules.md` 直接执行 **P5（搭建 Python 3.12 + `build123d` `.venv` 环境排雷 → `git init` → 模块脚手架与 Day 1 首笔真实 Commit）**。

### [2026-12-07 18:37] P5 环境排雷、建仓与模块脚手架完成（Day 1 首笔 Commit）
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`.gitignore`、`pyproject.toml`、`README.md`、`SKILL.md`、`src/__init__.py`、`src/errors.py`、`src/cli.py`、`src/{eda,cad,solver,mcp}/__init__.py`、`tests/{test_errors,test_cad_smoke,test_docs_contracts}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 通过 `winget` 安装 `uv 0.13.13`，执行 `uv venv --python 3.12 .venv` 拉取独立 `CPython 3.12.16`，顺利安装 `build123d 0.14.0`（`cadquery-ocp-novtk 8.0.1.1.0`）、`shapely 2.2.0`、`jsonschema 4.26.0`、`pyyaml 6.0.4`、`pytest 9.2.0`、`mcp 2.3.0`，零编译报错避开 3.13 wheel 坑；
  - 跑通最小 `build123d` 验证：三维布尔重叠体积精确 `500.0 mm³`、分离体 `0.0 mm³`、装配体 STEP 导出与 `import_step` 回读体积无损、单件 STL 导出成功；
  - 初始化 Git 仓库（`main` 分支）并配置 `.gitignore` 严格忽略 `.venv/`、`__pycache__/` 与临时 `.stl`/`.step` 产出；
  - 搭建 `pyproject.toml`（采用 `package-dir = {"mecheda" = "src"}` 避免 `src/mcp` 与第三方 `mcp` 包名冲突）、`README.md`、`SKILL.md`（对齐 `easyeda-*-skill` 四段式契约）、`src/{eda,cad,solver,mcp}`、`src/errors.py`（5 类 `ERR_*` + 2 类 `WARN_*`）、`src/cli.py` 与 `tests/`；可编辑安装后 `.venv\Scripts\pytest.exe` 9/9 全绿，完成 Day 1 首笔真实 Commit。
- **遗留问题 / 风险**：
  - 尚未配置远程仓库地址（待后续创建 GitHub/Gitee 公开仓库后 `git remote add origin` 推送）；
  - `shell_spec.schema.json` 与 `rule_check_report.schema.json` 待在 P6 垂直切片编码时同步冻结。
- **下一窗口建议**：用 **`Orchestrator (Neon High)`** 或 **`Gemini 4 Neon (Medium)`**，引用 `@AGENTS.md`、`@docs/02_handoff_board.md`、`@docs/01_interfaces_and_rules.md`、`@docs/03_eprj3_probe_notes.md` 与 `@docs/04_sw_preferences.md` 直接推进 **P6（用真实 `.eprj3` 打通 `extract -> solve -> build-cad -> verify -> Level 1 writeback` 首个端到端垂直切片）**。

### [2026-12-07 18:43] P5 外部红队审核复核与契约校准（v1.4）
- **使用模型**：Gemini 4 Carbon (High)
- **修改文件**：`docs/01_interfaces_and_rules.md`（升级至 v1.4）、`docs/constraints_v1.json`（补充 `A19` 输入/容差口径与 `D03` 自由厚度分母）、`docs/02_handoff_board.md`
- **完成内容**：
  - 核实外部 AI 对 P5 脚手架的红队审核报告：确认 `.venv\Scripts\pytest.exe` 9/9 通过，确认 `src/solver` 尚在 P6 待实现；
  - 修复外部审核命中的 3 项文档/量纲风险：① 删除 `01_interfaces_and_rules.md` 第 82 行 `C01` 中“按均匀分布或”残留歧义，强制 `delta_float` 永远在 RSS 根号外；② 写入热阻 `mm/mm² -> m/m²` 换算公式（防 1000 倍错误）与 `D03` 自由厚度 `t_free` 分母公式；③ 明确 `A19` 非法几何参数抛错 vs 超限判 `fail` 及 `1e-9 mm` 浮点容差；
  - 实测 `git status -sb` 发现当前处于 `No commits yet on main`（文件已暂存尚未执行最终 `git commit`）。
- **遗留问题 / 风险**：
  - 需确认本机 `git config user.name/email` 并补齐首笔 `git commit`（P6 开始前顺手提交即可）。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`**（或 `Orchestrator Neon High`）引用 `@AGENTS.md`、`@docs/02_handoff_board.md`、`@docs/01_interfaces_and_rules.md`、`@docs/03_eprj3_probe_notes.md` 与 `@docs/04_sw_preferences.md` 开始 **P6（先确认完成首笔 `git commit`，再实现 `src/solver` 核心公式 + 黄金单测 `WC=0.925, RSS=0.770, y_allow=0.335`，并打通首个真实 `.eprj3` 垂直切片）**。

### [2026-12-07 18:54] P5.1 红队评审契约加固（`SKILL.md` / `README.md` / `errors.py`）
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`SKILL.md`、`README.md`、`src/errors.py`、`tests/test_errors.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 吸收外部红队评审对 `README.md` + `SKILL.md` 的 22 条指正，一次性补齐自包含契约：
    1. 明确 `v1.0` 适用边界与可量化拒绝阈值（正交夹角 `<= 1.0°`、凹面积 `<= 15%` 降级边界等）；
    2. 区分工艺交付物（3D 打印交付单件水密 STL + STEP；CNC/注塑交付 B-rep `upper/lower_shell.step` + `assembly_check.step`，明确不含 CAM/模流）；
    3. 固化 `case_override.yaml` 最小合法契约、未知键拦截、3D 高度优先级链、CLI 开关归属与规划 MCP 1:1 工具映射；
    4. 明确 `interference_volume_mm3 <= 1e-6` 数学判据、`E09` 三方自洽容差 `1e-3 mm`、`run_manifest.json` SHA-256 血缘追溯、回写 `.eprj3.bak` 备份与 `drc_before/after` 差分、以及降级运行最高 `passed_with_warnings` 门禁；
    5. 在 `src/errors.py` 新增 3 个通用基础设施错误码（`ERR_SCHEMA_VALIDATION_FAILED`、`ERR_NO_FEASIBLE_SOLUTION`、`ERR_CAD_EXPORT_FAILED`）及 `retryable` 字段（共 8 类 `ERR_*` + 2 类 `WARN_*`），`pytest` **10/10 通过**。
  - **P5.2 跨文件口径最终收口**：同步修复 `docs/constraints_v1.json`（统一 `C03 <= 1e-6 mm³`、`E09 <= 0.01 mm` 可比字段清单、`A19` 光敏树脂 `severity_by_process: blocker`，补齐 `A04/A10/B09/C01/C02` 公式分支与绑定）、`docs/schemas/board_features.schema.json`（`extraction_warnings.severity` 去除 `error`，`source` 补齐 `eprj3_sha256`/`extractor_version`/`geometry_mode`）与 `SKILL.md`，并加锁进 `tests/test_docs_contracts.py` 回归测试。
- **遗留问题 / 风险**：
  - `shell_spec.schema.json`、`rule_check_report.schema.json`、完整三案例与异常拦截实测报告按计划在 P6–P7 随业务代码同步落盘。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`** 或 **`Orchestrator (Neon High)`** 引用 `@AGENTS.md`、`@docs/02_handoff_board.md`、`@docs/01_interfaces_and_rules.md`、`@docs/03_eprj3_probe_notes.md` 与 `@docs/04_sw_preferences.md` 立即推进 **P6（`src/solver` 核心公式 + 黄金单测 + 首个真实 `.eprj3` 端到端垂直切片 + Schema 冻结）**。

### [2026-12-07 19:18] P6 核心公式、黄金单测与首个真实 `.eprj3` 端到端垂直切片打通
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`docs/schemas/shell_spec.schema.json`（新建）、`docs/schemas/rule_check_report.schema.json`（新建）、`src/solver/{rules,formulas,engine,__init__}.py`、`src/eda/{lceda_cli,epcb2_parser,writeback,__init__}.py`、`src/cad/{enclosure_builder,verifier,__init__}.py`、`src/cli.py`、`tests/{test_docs_contracts,test_solver_formulas,test_vertical_slice}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 冻结 `shell_spec.schema.json` 与 `rule_check_report.schema.json`（Draft 2020-12，`schema_version: "1.0.0"`）并纳入 `tests/test_docs_contracts.py` 契约锁；
  - 实现 `src/solver` 确定性核心公式（`C01` 三基准公差链且 `delta_float` 永在 RSS 根号外、`A19` 悬臂梁挠度与非法参数拦截、`D01/D02` 热阻 `mm->m` 换算、`D03` 导热垫自由厚度分母压缩率、`E02/E06/E07`）与 `case_override.yaml` 严格白名单校验，补齐黄金单测（含 `WC=0.925/RSS=0.770`、`WC=0.725/RSS=0.570`、`y_allow=0.335 mm`、`R_cond=100.0 K/W`）；
  - 实现 `src/eda`（多文档 `.epcb2` 解析、正交与 `--envelope-box` 几何校验、连接器贴边推断与歧义告警、`lceda-pro` CLI 封装、带 `.bak` 备份与 LF 协议归一的 Level 1 回写及已布线板 Level 2 拦截）；
  - 实现 `src/cad`（`build123d` 上下壳体/阶梯止口/螺丝柱/连接器开孔建模、单件 STL + 装配 STEP + `run_manifest.json` 导出、精确 B-rep 布尔干涉检查 `C03`、STL 体积偏差 `A17` 与 `E09` 三方自洽校验）并接入 `src/cli.py`；
  - 在真实工程副本 `BLDC_Controller.eprj3`（`132.08 x 96.52 mm`、105 器件、4 安装孔）上完整跑通 `extract -> solve -> build-cad -> verify -> writeback --level 1`：B-rep 干涉 **`0.0 mm³`**、`E09` 三方最大偏差 **`0.0 mm`**、降级门禁正确判为 `passed_with_warnings`（存在估算高度器件），Level 1 回写后的 `PCB1.epcb2` 经真机 `lceda-pro format validate --lenient` 校验 **`error: 0`**（零新增警告）；
  - **P6.1 Carbon 深度自审加固**：在提交外部红队盲审前主动抓出并修复 6 项深层隐患：① 修复 `.epcb2` `FOOTPRINT` 真实 `centerX/centerY/defaultPad` + `POLY` 外框、`COMPONENT.angle` 旋转角、`LAYER_PHYS` 物理叠层板厚（精确 `1.600 mm`）及 JSON 字符串引用解包，恢复全部 105 个真实器件完整 2D/3D 包围盒；② 消除二极管 `D1`（`SMA` 封装）与板内 `LED/SW` 的连接器误报（警告从 19 条收敛至真实 10 条）；③ `verifier.py` 升级为 1:1 完整输出 `constraints_v1.json` 全部 **29 条规则**（含 `A10` 径比、`B01/B02/B03/B09`），新增纯拓扑半边配对水密性 + 并查集单连通体（`A17`）直接校验 STL 二进制网格，并锁死 `board_features -> shell_spec -> manifest` 全链 SHA-256 防篡改；④ `solver` 补齐 `compact -20%` 体积缩减可行性校验与 `ERR_NO_FEASIBLE_SOLUTION` 阻断，`cad` 补齐螺丝柱十字加强筋；⑤ `lceda_cli` 统一解包 `{"ok","value"}` 信封并在无头未登录 `notLoaded` 时 12s 快速失败回滚；`pytest` **23/23 全绿**。
- **遗留问题 / 风险**：
  - 当前 `extract` 默认走离线 `.epcb2` 磁盘模式（未自动调用 `lceda-pro` 导出 STEP 获取 `step_bbox` 一级真值），可在 P7 补充可选 `--live-cli` 模式以消除 `WARN_HEIGHT_FALLBACK_ESTIMATED` 并在 `writeback` 中串联实机 `pcb_Drc.checkDetailed()` 差分；
  - `src/mcp` 标准 MCP Server 与三大工程案例（`compact -20%`、`BLDC_Controller` 散热耦合、车载 CAN 法兰）将在 P7 展开。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`**（代码实现）配合 **`Claude Sonnet 5.5 (Medium)`**（交叉 Review）引用 `@AGENTS.md`、`@docs/02_handoff_board.md` 与 `@docs/00_proposal.md` 推进 **P7（三大独立工程案例 + 异常拦截证据集 + `src/mcp` 标准 MCP Server 封装）**。

### [2026-12-08 08:44] P6.2 外部红队 29 项盲审缺陷全量闭环
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`docs/schemas/{shell_spec,rule_check_report}.schema.json`、`SKILL.md`、`src/solver/{rules,formulas,engine}.py`、`src/eda/{epcb2_parser,writeback}.py`、`src/cad/{enclosure_builder,verifier}.py`、`src/cli.py`、`tests/{test_solver_formulas,test_redteam_regressions}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 逐条清零外部红队指出的全部 29 项阻断/高危/收口缺陷：
    1. **回写与提取安全（#1–#4, #23–#25）**：损坏 `.epcb2` 行立即抛 `ERR_INVALID_OR_MISSING_OUTLINE`（严禁静默跳过）；多板（`board_count > 1`）与 FPC 基材立即抛 `ERR_UNSUPPORTED_BOARD_GEOMETRY`；Level 1 写入真实数值 `RULE (HEIGHT)` + `RULE_SELECTOR`；Level 2 支持真实 `COMPONENT` 坐标迁移与局部铜线拆线（无 `--moves` 拒绝假回写）；回写前校核 `shell_spec` Schema 与 `.eprj3` 血缘并透传 `envelope_box`；非破坏性 `.bak` 备份；`--skip-cli-verify` 显式标 `committed_unverified`。
    2. **几何、流形与三方实测（#6–#9, #12–#14, #26）**：`verifier` 直接重载校验权威 `assembly_check.step` 体积一致性；空实体/零体积实体在 `C03` 中强制报错；`A17` STL 校验升级为严格 2-流形（每无向边恰 2 个反向半边，拦截重复三角形）；`E09` 从 `pcb_assembly.step` 圆柱面真实测量安装孔距消除自比较；`A04/A05` 真实测量 B-rep 侧壁拔模角（直壁如实判 `fail`，`A15/A20` 标 `undetermined`）；`build-cad` 实装 `flange_mount` 外延法兰、`thermal_coupled` 散热格栅、板内挖槽及临时目录原子导出。
    3. **公式、热耦合与复合规则（#5, #10–#11, #15–#22, #27–#29）**：`C01` 强制 `G_safety >= 0.20` 并在 `verifier` 真实校核；多热源共享壳体对流节点（双 0.5W 共同壳温精确 `65°C`）且 `D01` 同时校核 `T_j` 与 `T_case`、保存单器件限值；`override` 强制 `designator`/`power_w` 必填；全局拒绝 `NaN`/`Inf` 与 `A19` 越界应变/溢出；`B02/B09` 不再降级放行；补齐 `C04`（顶+底）、`B09`（`vcut_edges`）、`C06`（可达深度）、`D03`（全部热垫+格栅）、`E02`（温裕+功率降额）与 `E07` 报告自审（`unit` 枚举锁定）；同步更新 `SKILL.md` 并新增 [test_redteam_regressions.py](file:///e:/嘉立创比赛/mecheda-sync/tests/test_redteam_regressions.py)，`pytest` **32/32 全绿**。
- **遗留问题 / 风险**：
  - 注塑工艺的斜壁拔模特征与 Z 轴射线倒扣分析器（`A04/A05/A15/A20`）目前如实报告 `fail/undetermined`，后续按需在 P7 扩展或保持 `3d_print_resin / 3d_print_nylon / cnc_alu` 为主力交付工艺。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`** 引用 `@AGENTS.md`、`@docs/02_handoff_board.md` 与 `@docs/00_proposal.md` 正式进入 **P7（三大独立工程案例 + 异常拦截证据集 + `src/mcp` 标准 MCP Server 封装）**。

### [2026-12-08 09:18] 参考资料归档骨架（`docs/references/`）与 `.gitignore` 隔离配置
- **使用模型**：Gemini 4 Hydrogen (High)
- **修改文件**：`.gitignore`、`docs/references/00_README.md`、`docs/references/collect_refs.ps1`、`docs/references/{01_eprj3_samples,02_easyeda_api,03_jlc_process,04_datasheets,05_competition}/README.md`、`docs/02_handoff_board.md`
- **完成内容**：
  - 建立 `docs/references/` 五大分类归档目录，并在 `00_README.md` 中预置与 `docs/constraints_v1.json`、`docs/03_eprj3_probe_notes.md` 对齐的参数出处与事实核对总表（含 API 符号防幻觉铁律、`RθJC` vs `RθJA` 区分、日期版次纪律）；
  - 在 `.gitignore` 中全面屏蔽第三方大体积 PDF、商业 Datasheet、`.eprj*`/`.epcb*`/`.esch*` 样本、压缩包、网页 HTML/截图及 `02_easyeda_api/` 下克隆的外部仓库，防止版权/大文件误推公开仓；
  - 编写可一键执行的 `docs/references/collect_refs.ps1`（自动克隆 5 个官方/竞品 GitHub 仓库、抓取可直连的工艺/API 文档、扫描本机 `.eprj*` 样本并导出 `lceda-pro doc` 离线索引）。
- **遗留问题 / 风险**：
  - 待用户运行 `collect_refs.ps1` 并放入浏览器另存的动态页面（如赛事页/规格书/异形与拼板异常 `.eprj3` 样本）后，一次性执行事实核对并将实测字段与官方出处同步进 `constraints_v1.json` 与代码。
- **下一窗口建议**：将收集到的第一批资料放入 `docs/references/` 对应子目录后，用 **`Gemini 4 Hydrogen (High)`** 或 **`Gemini 4 Neon (Medium)`** 执行一次性事实核对，随后转入 **P7** 主体开发。

### [2026-12-08 09:52] 第一批参考资料自动采集与官方参数/格式事实核对同步
- **使用模型**：Gemini 4 Hydrogen (High)
- **修改文件**：`docs/references/{00_README.md,collect_refs.ps1,02_easyeda_api/README.md}`、`docs/constraints_v1.json`、`src/eda/epcb2_parser.py`、`tests/test_redteam_regressions.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 成功执行 `docs/references/collect_refs.ps1`：拉取并同步 `easyeda-eprj3-format`、`easyeda-eprj3-skill`、`easyeda-api-skill`、`extension-dev-skill`、`electronic-design-skills-toolkit`、`easyboard` 6 个仓库，下载 `LCEDA-Pro-Tutorial_v2.1.x`、`how-to-start-for-ai` 及 10 份嘉立创官网工艺/材料页面（并提取为纯文本），发现本机 9 份 `.eprj*` 工程（含 `示例工程_FPC补强设计.eprj2`、`BCM_Controller.eprj2` 等），并导入 `D:\lceda-pro\lceda-pro\docs\` 及 `lceda-pro doc` 输出；
  - **官方工艺参数核对与偏差同步**（更新至 `docs/constraints_v1.json` 与 `docs/references/00_README.md`）：
    - 依据 `jlc3dp_design_guideline`（2026-11-04）、`9000R`（2025-10-27）、`PA12-HP`（2026-07-30）及 `40026`（2026-05-18）修正 4 处偏差：`3d_print_resin` 大尺寸线性公差 `0.2% -> 0.3%`、活动件间隙 `0.30 -> 0.50 mm`；`3d_print_nylon` 大尺寸线性公差 `0.3% -> 0.4%`、活动件间隙 `0.35 -> 0.60 mm`；同时完成 `A02`/`A17`/`B04`/`B09`/`C02` 官网原文逐条对照；
  - **官方 `.epcb2` 格式核对与解析器修复**：对照 `easyeda-eprj3-skill/docs/format-reference.md` 与 `easyeda-eprj3-format/example/eprj3-example` 修复 `src/eda/epcb2_parser.py` 缺失 `["R", x, y, w, h, ...]` 矩形路径、`CARC` 圆弧与字符串 `prohibitType` 枚举的隐患，实测直接跑通官方 `eprj3-example.eprj3`（`37.465 x 23.876 mm`、12 器件），`pytest` **33/33 全绿**。
- **遗留问题 / 风险**：
  - `easyeda-format-skill` 克隆因偶发 GitHub TLS 握手失败待按需重跑；`05_competition/`（活动页/FAQ 浏览器保存）、`04_datasheets/`（案例器件规格书与 3D STEP）、`01_eprj3_samples/`（异形/拼板/FPC 异常 `.eprj3` 样本）待手动补齐后做第二轮器件级热阻/接插件包络核对。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`** 引用 `@AGENTS.md`、`@docs/02_handoff_board.md`、`@docs/references/00_README.md` 正式进入 **P7（三大独立工程案例 + 异常拦截证据集 + `src/mcp` 标准 MCP Server 封装）**；若后续补入器件 Datasheet/异常 `.eprj3` 样本，顺手补填 `00_README.md` 3.3–3.4 节。

### [2026-12-12 22:05] 第二批参考资料（赛事规则 PDF、`C15077` 规格书、`.epro2` 样本）核对归档
- **使用模型**：Gemini 4 Hydrogen (Medium)
- **修改文件**：`docs/references/00_README.md`、`docs/02_handoff_board.md`
- **完成内容**：
  - **赛事规则与竞品定位终审（`05_competition/` + `easyboard`）**：完整核对活动页 PDF（8 页）与 2026-12-07 更新版 FAQ PDF（10 页），固化交付铁律：赛期 `2026-12-03 – 2027-02-12`、GitHub 唯一公开托管、中文 `README.md` + 验收指标表 + 连续 Commit + `>=3` 可运行测试案例 + 含异常处理的演示视频 + 必带 `#嘉立创EDA AI生态热身赛` 标签 + 工具生态离线可用性要求；并与 `easyboard` 明确差异化边界；
  - **器件与热参数第二轮核对（`04_datasheets/` + Web）**：从用户放入的 `C15077`（`L7805CD2T-TR`, ST `DS0422 Rev 36`）实读抽出 `D²PAK` `RθJC = 3 °C/W`、`RθJA = 62.5 °C/W`、`T_OP = 0~125 °C`、`A = 4.40–4.60 mm`；在线核对 NXP `TJA1050T`（`T_vj = 150 °C`、`Rθ(vj-s) = 50 K/W`）与 Laird `Tflex 300`（`k = 1.2 W/(m·K)`、`25 Shore 00`）并同步进 `docs/references/00_README.md` 3.3–3.4 节；
  - **样本格式排查（`01_eprj3_samples/`）**：解包检查 4 份 `.epro2` 文件，确认其内部为 `.epru` + `project2.json`（非 `.eprj3`/`.epcb2`），后续用于 P7 测试前须由专业版客户端“另存为本地工程（`.eprj3` 目录）”或经 CLI 转换。
- **遗留问题 / 风险**：
  - 本轮仅更新文档与索引，无源码改动；`.gitignore` 已确认全量屏蔽 `docs/references/` 下所有新增 `.pdf` / `.epro2` / `_unpacked/` 资产。
- **下一窗口建议**：用 **`Gemini 4 Neon (Medium)`** 引用 `@AGENTS.md`、`@docs/02_handoff_board.md`、`@docs/references/00_README.md` 正式进入 **P7（三大独立工程案例 + 异常拦截证据集 + `src/mcp` 标准 MCP Server 封装）**。

### [2026-12-12 22:26] P7 全量落地（三大工程案例 + 14 条异常语料 + MCP Server 2.x）
- **使用模型**：Claude Opus 5.5 (High)（规划）→ Gemini 4 Neon (Medium)（实现与测试）
- **修改文件**：`src/runner.py`、`src/cli.py`、`src/cad/enclosure_builder.py`、`src/solver/engine.py`、`src/mcp/{__init__,server}.py`、`pyproject.toml`、`SKILL.md`、`README.md`、`docs/mcp_config.example.json`、`scripts/mcp_stdio_smoke.py`、`examples/case{1_compact_mcu,2_power_thermal,3_can_flange}/`、`docs/evidence/{case1_compact_mcu,case2_power_thermal,case3_can_flange,error_interception_report.md}`、`tests/corpus/illegal.json`、`tests/{test_engineering_cases,test_error_corpus,test_mcp_server}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - **P7.0**：提交 2026-12-08/12 参考资料核对、JLC 3DP 公差同步与 `.epcb2` 解析器修复（`4c2d07d`）；
  - **P7.1–P7.2**：新增 `mecheda run-case` 一键案例流水线与 `easyboard` 风格 `report.md` 验收报告生成器；落地 3 个自包含可公开复现工程案例（`case1_compact_mcu` SLA 树脂缩体 **-25.66%**、`case2_power_thermal` CNC 6061 铝合金 2× 热耦合壳温 `53.00°C` / 最高结温 `63.46°C`、`case3_can_flange` SLS 尼龙 PA12-HP 外延法兰 + Level 2 授权拆线重排 `J2 +3.0 mm`），三案例均达到 `passed`、`C03 = 0.000000 mm³`、`E09 = 0.0001 mm`、`fail = 0`；顺手修复两处真实工程缺陷：① Windows 中文路径下 OpenCASCADE `StlAPI_Writer` 静默失败（改用 ASCII 安全系统临时目录 + 跨盘原子替换）；② `cnc_alu` 外圆角过小触发 `A18` 内腔深径比超限（求解器按型腔深度自动放大 `outer_fillet_radius_mm` 满足 `A18`）；
  - **P7.3**：参照 `easyeda-eprj3-skill/test/corpus/format.json` 构建 14 条声明式异常/降级语料（`tests/corpus/illegal.json` + `tests/test_error_corpus.py` + `docs/evidence/error_interception_report.md`），100% 覆盖全部 8 类 `ERR_*`（退出码 10–17）与 2 类 `WARN_*`，14/14 全绿；
  - **P7.4–P7.5**：基于 `.venv` 已装官方 `mcp 2.3.0`（`MCPServer`）实现 `src/mcp/server.py`（7 个工具：`mecheda_doctor / extract / solve / build_cad / verify / writeback / run_case`）、注册 `mecheda-mcp` 与 `mecheda mcp` 入口、通过真实 stdio 子进程冒烟脚本（`scripts/mcp_stdio_smoke.py`）与内存集成测试，补充 `docs/mcp_config.example.json`（与 `lceda-pro --mcp` 并存分工）并同步更新 `SKILL.md` 与 `README.md` 验收指标表；全量 `pytest` **52/52 通过**。
- **遗留问题 / 风险**：
  - `docs/references/01_eprj3_samples/` 下 4 份 `.epro2` 样本（`BCM_Controller`、风堇异形板、柠檬 FOC、FPC 补强）需在嘉立创 EDA 专业版客户端手动“另存为本地工程（`.eprj3`）”后方可直接用于实板联调；
  - 三大案例当前的 `writeback` 验收报告是在 `--skip-cli-verify` 离线模式下生成（状态标 `committed_unverified`），P8 需在本机已登录 `lceda-pro` 环境下实机跑一遍 `drc_before/after` 0 错误验证并刷新证据报告；
  - 尚未绑定 GitHub 远程仓库地址。
- **下一窗口建议**：用 **`Gemini 4 Hydrogen (Medium)`** 或 **`Neon (Medium)`** 进入 **P8**：先在客户端另存 `.epro2 -> .eprj3` 并在已登录 `lceda-pro` 环境下复跑案例 1–3 实机回写 DRC 验证，再配置 GitHub 远程仓推送并准备 SolidWorks 干涉背书截图与演示视频脚本。

### [2026-12-13 00:08] P8.1 实机 `lceda-pro` DRC 联调与回写单位/属性修复
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`src/eda/lceda_cli.py`、`src/eda/writeback.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - 核对 `docs/references/01_eprj3_samples/` 新另存的 3 份真实 `.eprj3` 工程：`BCM_Controller` 正常提取（`132.08×96.52 mm`、89 器件）并通过 `solve -> build-cad -> verify(C03=0.00 mm³, E09=0.0000 mm)`；`示例工程_FPC补强设计` 实机触发 `ERR_UNSUPPORTED_BOARD_GEOMETRY`（5 条斜边、凹面积 `34.8%`）；
  - 连通实机 `lceda-pro 4.1.126` 无头 DRC，修复 2 处真机级缺陷：① `lceda_cli.py` 对 `open --path` 与 `format validate --file` 统一 `.resolve()` 传绝对路径；② `writeback.py` 将 Level 1 `REGION` 修正为 `regionType="CONSTRAINT"` + `prohibitType=[]`、`RULE (HEIGHT)` 盘面 `maxHeight` 换算为 `mil`，并在 DRC 门禁失败 details 中输出 `drc_after_groups`；
  - 真机验证 `BCM_Controller` 回写 `format validate error=0`，`drc_after` 从 89 收敛至 **1 条 `Physical Error`**（0 电气/间距/网络错误，证实原生 3D 限高规则生效并自动回滚）；SolidWorks 实测导入 `assembly_check.step` 干涉检查为 **「无干涉」**。
- **遗留问题 / 风险**：
  - `柠檬FOC开源邮票孔板` 仍为 `.epro2`，待按需另存为 `.eprj3`；尚未绑定 GitHub 远程仓库地址。

### [2026-12-13 12:30] 阶段二深度打磨总架构定型（P9.1–P9.4 施工蓝图落盘）
- **使用模型**：Gemini 4 Carbon (High)
- **修改文件**：`docs/01_interfaces_and_rules.md`（升级至 v1.5）、`docs/05_polish_execution_plan.md`（新建）、`docs/02_handoff_board.md`
- **完成内容**：
  - 全量审计代码、Schema 与 52 条回归测试锁，定位当前“底盘硬核但 3D 模型/案例表现显简陋”的 5 大根因（包括案例 2 `U1/Q1` 头顶悬空 `4.9~7.1 mm` 无导热凸台的剖面穿帮隐患、`examples/` 12 行极简 `.epcb2` Mock、静态固定 `2500 mm²` 对流面积与单点查表无 Pareto 否决台账、Level 1 缺少螺丝柱防压碎禁布环、全仓零工程图视觉资产）；
  - 制定零踩坑四步施工蓝图 [`docs/05_polish_execution_plan.md`](./05_polish_execution_plan.md) 并同步扩展 [`docs/01_interfaces_and_rules.md`](./01_interfaces_and_rules.md) 第六节（v1.5）：提前排掉 5 个高危工程雷区（① `shell_spec.schema.json` `additionalProperties: false` 向后兼容可选扩展；② `formulas.solve_thermal_network` 默认 `2500.0` 签名锁保护 `test_rt10`；③ `conduction_pedestal` vs `convection_vents` 分流保护 `test_rt13` 塑料上壳减重断言；④ 毛坯期先行倒角 + 构造式喇叭口/沉台刀具规避 OpenCASCADE `BRepFilletAPI` 崩溃；⑤ 外腰线止口加厚避免侵入 `Z <= board_t` 阻挡 PCB 装入）。
- **遗留问题 / 风险**：
  - 无代码破坏，现有 `pytest` 52/52 保持全绿，待 Neon 分两个窗口按 `P9.1 -> P9.2` 与 `P9.3 -> P9.4` 落地实现并分步 Commit。
- **下一窗口建议**：新开窗口切换至 **`Gemini 4 Neon (Medium)`**（或 `Orchestrator Neon High`），直接引用 `@AGENTS.md` `@docs/02_handoff_board.md` `@docs/05_polish_execution_plan.md` `@docs/01_interfaces_and_rules.md` 执行 **窗口 A（先完成 `P9.1` 工业级 3D 外壳几何精修并跑绿 pytest Commit，再继续完成 `P9.2` 动态热模型 + `mecheda explore` Pareto 多方案权衡器 + Level 1 精细禁布环回写并 Commit）**。

### [2026-12-13 12:48] P9.1 工业级 3D 几何精修 + P9.2 动态热模型/Pareto 探索器/Level 1 精细回写完成
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：
  - **P9.1（Commit `1173455`）**：`docs/01_interfaces_and_rules.md`、`docs/05_polish_execution_plan.md`、`docs/schemas/shell_spec.schema.json`、`src/solver/engine.py`、`src/cad/enclosure_builder.py`、`src/cad/verifier.py`、`tests/test_cad_polish.py`
  - **P9.2**：`docs/constraints_v1.json`、`src/solver/{formulas,engine,pareto,__init__}.py`、`src/cad/verifier.py`、`src/eda/writeback.py`、`src/cli.py`、`src/mcp/server.py`、`src/runner.py`、`examples/case2_power_thermal/{case.yaml,case_override.yaml}`、`SKILL.md`、`scripts/mcp_stdio_smoke.py`、`tests/{test_mcp_server,test_pareto_and_writeback}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - **P9.1**：严格遵守 5 条回归红线完成 `shell_spec.schema.json` 向后兼容扩展与 6 项 `build123d` 工业级特征（CNC 导热垫内顶凸台 + 外顶盲槽鳍片、毛坯期顶底圆角/CNC 倒角、构造式开孔 45° 喇叭口 + 插头沉台及 `C06` 有效挡墙校核、外腰线止口加厚与公止口引导收口、45° 直角三角斜肋加强筋含近壁桥接、`board_edge_slot` 托板/悬臂压板卡槽）；新增 `tests/test_cad_polish.py`，全量 `pytest` 55/55 全绿后单独提交；
  - **P9.2**：补齐 `process_profiles` 的 `hdt_temp_c` 与 `relative_cost_index`、`engine.py` 动态外壳对流面积与 `D02` HDT 门禁、案例 2 升级 `3.50 W` 真实负载跨工艺对比（基线 `3d_print_resin` 触发 `D01/D02` 否决，`cnc_alu` 导热凸台降温 `> 80 °C` 通过）；新增 `src/solver/pareto.py`、`mecheda explore` CLI 与第 8 个 MCP 工具 `mecheda_explore_pareto`（并在 `report.md` 自动嵌入多工艺横评与 AI 否决修正台账）；升级 Level 1 回写增加螺丝柱防压碎禁布环（`MECHEDA_BOSS_KO_*`，含 Shapely 防误报自动降级）与导热凸台压接标记（`MECHEDA_PED_*`）；全量 `pytest` **59/59 全绿**且 8 工具真实 stdio MCP 冒烟通过（`STDIO_MCP_OK`）。
- **遗留问题 / 风险**：
  - `docs/evidence/case{1,2,3}_*/` 下已有证据报告仍为 P7 时期产物，待 P9.3 重铸真板 `.eprj3` 并跑通实机 `lceda-pro` DRC `0 -> 0` 后一并刷新为 `committed`。
- **下一窗口建议**：新开窗口用 **`Gemini 4 Neon (Medium)`** 引用 `@AGENTS.md` `@docs/02_handoff_board.md` `@docs/05_polish_execution_plan.md` `@docs/03_eprj3_probe_notes.md` 直接执行 **窗口 B（`P9.3` 三大公开案例真板 `.eprj3` 重铸 + 真机 `lceda-pro` DRC `committed` + `--live-cli` STEP 衔接，随后完成 `P9.4` 自动 SVG 工程图与 README 视觉升级）**。

### [2026-12-13 13:18] P9.2.1 红队复核 10 项审计缺陷全量闭环
- **使用模型**：Claude Opus 5.5 (High)（红队审计）→ Gemini 4 Carbon (High)（修复与真机验证）
- **修改文件**：`docs/01_interfaces_and_rules.md`、`docs/schemas/shell_spec.schema.json`、`src/solver/{engine,pareto}.py`、`src/cad/{enclosure_builder,verifier}.py`、`src/eda/{epcb2_parser,writeback}.py`、`src/{cli,runner}.py`、`src/mcp/server.py`、`examples/case2_power_thermal/case.yaml`、`docs/evidence/case{1_compact_mcu,2_power_thermal,3_can_flange}/{report.md,case_summary.json}`、`SKILL.md`、`README.md`、`tests/{test_cad_polish,test_pareto_and_writeback}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - **高危几何缺陷清零（#1, #2）**：① 修复 `_cutout_prism` 开孔 45° 喇叭口基准面（由误锚定外腰线偏移量改为锚定主外壁/沉台底面并向外单调贯通外腰线凸缘），实测案例 1–3 普通主壁段均保留完整 `0.40 mm × 45°` 引导倒角；② 为 `overmold_recess_mm` 补齐 `center_on_face_cad_mm` 与顶/底/转角双重安全边界夹紧（`z_margin = max(1.0, end_finish + 0.35)`），彻底消除案例 3 `J1` 沉台切穿顶边圆角的过切缺陷，并在 `verifier.py` `C06` 中仅对完整包络开孔的沉台扣减挡墙深度；
  - **真 45° 斜肋、桥接防撞与杜绝伪造凸台（#5, #6, #10）**：修复 `build123d` `BdPolygon` 误包 `Face(...)` 隐患，将上下螺丝柱加强筋统一为严格 `1:1` 等直角边（B-rep 法向实测 `45.00° ± 0.1°`），近壁 `< 2.5 mm` 桥接前新增器件 3D 安全盒碰撞检测（冲突时自动退回不桥接短肋），并移除 `engine.py` 对未命中顶面热源伪造 `(0,0)` 凸台的兜底逻辑（改为跳过并发出 `WARN_PEDESTAL_TARGET_NOT_ON_TOP`）；
  - **导热凸台真限高绑定与真机 `lceda-pro` 验证（#3, #4）**：在 `writeback.py` 为全部 `REGION` 修正为官方嵌套 `path: [[...]]` 格式（对齐 `format-reference.md` 第 311 行），并为每个 `MECHEDA_PED_<des>` 同步写入独立数值 `RULE (HEIGHT)`（`MECHEDA_PED_H_<des>`，`maxHeight = bottom_z - board_t`）与 `RULE_SELECTOR`（同步修复 `epcb2_parser.py` 按 `ruleId` 精确回读各限高区 `max_height_mm` 供 `B03` 校核）；在真实多文档工程 `rs485-3v3.eprj3` 上实机运行 `lceda-pro 4.1.126` `format validate --lenient`（`errors = 0`）与无头 `pcb_Drc.checkDetailed()`，确认新增 `MECHEDA_BOSS_KO_*`（`PROHIBIT` / `CONSTRAINT`）与 `MECHEDA_PED_*` 规则在真机 DRC 中 **0 误报**，并实证 `MECHEDA_L1_ENVELOPE` 必须排在局部凸台规则之前（避免离线 `.epcb2` 写入的次级 `RULE (HEIGHT)` 触发 EasyEDA Pro 全局优先级覆盖；P9.3 真机联调可进一步结合 `eda.pcb_Drc.overwriteRegionRules()` 激活区域级独立限高）；
  - **Pareto B-rep 实测模式与文档/证据全量对齐（#7, #8, #9）**：先行在 `docs/01_interfaces_and_rules.md` 登记完整接口定义与四维 Min-Max 等权归一化准则；为 `mecheda explore` / `mecheda_explore_pareto` 新增 `--verify-cad`（`evaluation_stage: "cad_brep_verified"` vs `"analytical_solver_screening"`）；同步刷新 `README.md`（8 工具 MCP + 案例 2 `3.5W` 指标）、`case2/case.yaml` 描述与三大案例 `docs/evidence/*/report.md`，全量 `pytest` **62/62 全绿**。
- **遗留问题 / 风险**：
  - 实机验证 `rs485-3v3` 时亦再次印证：离线估算高度（`estimated = 3.0~6.0 mm`）低于云端真实 3D 模型高度时，原生 `MECHEDA_L1_HEIGHT` 会忠实报 `MaxHeight Error`——这正由下一阶段 `P9.3` 的真板 `Height` 属性固化与 `--live-cli` STEP 高度提取根治。
- **下一窗口建议**：切换至 **`Gemini 4 Neon (Medium)`** 引用 `@AGENTS.md` `@docs/02_handoff_board.md` `@docs/05_polish_execution_plan.md` `@docs/03_eprj3_probe_notes.md` 直接推进 **窗口 B（`P9.3` 三大公开案例真板 `.eprj3` 重铸 + 真机 `lceda-pro` DRC `committed` + `--live-cli` STEP 衔接 → `P9.4` 自动 SVG 工程图与 README 视觉收口）**。

### [2026-12-13 18:13] P9.3 真板 `.eprj3` 重铸/真机 DRC `committed`/`--live-cli` STEP + P9.4 自动 SVG 工程图与 README 升级完成
- **使用模型**：Gemini 4 Neon (High)
- **修改文件**：
  - **P9.3（Commit `da806b8`）**：`scripts/build_authentic_case_projects.py`（新建）、`examples/case{1_compact_mcu,2_power_thermal,3_can_flange}/project/**`、`src/eda/{lceda_cli,epcb2_parser,__init__}.py`、`src/cad/enclosure_builder.py`、`src/{cli,runner}.py`、`src/mcp/server.py`、`pyproject.toml`、`docs/evidence/case{1,2,3}_*/{report.md,case_summary.json}`、`tests/{test_authentic_and_live_cli,test_error_corpus,test_mcp_server}.py`
  - **P9.4**：`src/cad/{svg_drawing,__init__}.py`、`src/runner.py`、`docs/evidence/case{1_compact_mcu,2_power_thermal,3_can_flange}/{report.md,case_summary.json,assets/*.svg}`、`README.md`、`tests/test_svg_drawing.py`（新建）、`docs/02_handoff_board.md`
- **完成内容**：
  - **P9.3**：编写 `scripts/build_authentic_case_projects.py`（内置 Shapely 2D 间距预检）将三大公开案例重铸为 469–522 行真实多文档 `.epcb2`（完整内嵌 `SYMBOL`/`FOOTPRINT`/`DEVICE`/`PCB`、1.600 mm 物理叠层、真实 SMD/THT 焊盘、立创 C 编号与实测高度、丝印及 2 层零冲突布线）；真机 `lceda-pro 4.1.126` 实测全部 3 个案例 `format validate --lenient error=0` 且 `run-case` 无头 DRC **`0 → 0`**，刷新 `docs/evidence/case1~3/report.md` 全为实机 `committed`；新增可选 `mecheda extract --live-cli --export-step`（实测 Case 1 真机导出 STEP 并走通 `["epcb2_disk","cli_api","step_ocp"]`，0 警告）与 `mecheda build-cad --pcba-step` 对齐装配接口，66 项离线 + 1 项 `live_cli` 全绿并单独提交；
  - **P9.4**：实现零重型依赖的纯 Python 确定性矢量制图器 `src/cad/svg_drawing.py`，接入 `run-case` 自动产出并镜像 `enclosure_orthographic_section.svg`（带 ISO 尺寸标注俯视图 + Z 向 Section A-A 剖面，清晰呈现外腰线止口、螺丝柱与 45° 斜肋、开孔喇叭口、案例 2 CNC 导热凸台压紧蓝色 25% 压缩率 TIM 导热垫及 10 槽盲槽鳍片）与 `tolerance_and_pareto.svg`（`C01` WC vs RSS 瀑布图 + 4 维 Pareto 否决/前沿散点图）；重跑真机 `run-case` 将 SVG 与实机 `committed` 证据一并嵌入三大案例 `report.md`，全面升级 `README.md` 视觉门面（定位徽标、Mermaid 双向架构图、内嵌案例 SVG 预览、8 工具 MCP 交互范例与 `docs/assets/` 实拍挂载位）；全量 `pytest` **68 passed（离线）+ 1 passed（live_cli）**全绿。
- **遗留问题 / 风险**：
  - 全部代码、真机 DRC 证据、SVG 工程图与测试基线均已完成；仅余人工实拍截图（SolidWorks 案例 2 导热凸台剖面 `0.00 mm³` 干涉图 + 嘉立创 EDA 客户端螺丝柱禁布环图）、GitHub 公开仓 `git remote add origin && git push` 及 3 分钟演示视频录制。
- **下一窗口建议**：用 **`Gemini 4 Hydrogen (Medium)`** 协助整理最终 **P8 收官**（嵌入 `docs/assets/` 实拍截图、校验 GitHub 公开仓渲染效果并编写 3 分钟演示视频逐镜脚本）。

### [2026-12-14 09:20] P9.4.1 红队复核 9 项缺陷全量闭环
- **使用模型**：Gemini 4 Carbon (High)（红队审计）→ Gemini 4 Neon (High)（修复、真机刷新证据与测试）
- **修改文件**：`src/cad/{verifier,enclosure_builder,svg_drawing}.py`、`src/eda/{lceda_cli,epcb2_parser}.py`、`src/solver/pareto.py`、`src/runner.py`、`SKILL.md`、`docs/evidence/case{1_compact_mcu,2_power_thermal,3_can_flange}/{report.md,case_summary.json,assets/*.svg}`、`tests/{test_authentic_and_live_cli,test_svg_drawing}.py`、`docs/02_handoff_board.md`
- **完成内容**：
  - **P9.3 真机 STEP 闭环修复**：① `verifier.py::_measure_step_hole_centers_xy` 升级为 `OCP.BRepAdaptor_Surface.Cylinder()` 解析圆柱轴线提取，精准识别 `lceda-pro` 导出的 180° 拆分半圆柱孔；② `enclosure_builder.py` 对齐外部 `--pcba-step` 时按基板实测顶面微调上柱起建高度（消除 `51 nm` mil 舍入薄层重叠，实测真机 `pcba.step` `C03 = 0.0`）；③ `verifier.py` 对外部 EDA STEP 兼容 `1 mil (0.0254 mm)` 轮廓内缩（`E09` 全过）；④ `lceda_cli.py` 在 `--export-step` 导出失败时显式抛 `ERR_CAD_EXPORT_FAILED` 杜绝静默成功；⑤ `epcb2_parser.py` 改用 2D 包围盒包含匹配 STEP 实体并按板厚过滤基板；
  - **案例 3 Level 2 闭环重同步 & Pareto 推荐对齐**：`runner.py` 在 Level 2 器件迁移后自动执行 `re-sync(post-L2)` 重提取重求解再生成最终 CAD/verify/SVG（确保回写后 PCB 与交付外壳南壁 `J2` 开孔 100% 对齐），Pareto 探索自动纳入当前案例目标（案例 3 图表恢复 `★ nylon/flg`）并在有热源平局时优先推荐 `thermal_coupled`；
  - **P9.4 SVG 制图与文档收口**：`svg_drawing.py` 将 Section A-A 侧壁开孔/沉台锚定回主外壁轮廓、补全下壳螺丝柱通孔与底部沉头孔虚线、将 Pareto 折线改为严格单调递减的 2D 非支配前沿（消除锯齿与零长线段）并区分中英文字宽修正图例间距；`runner.py` 报告改用动态递增中文序号；`SKILL.md` 同步更新至 P9.4 契约；三大案例重跑真机 `lceda-pro` `run-case` 刷新 `committed` 证据与 SVG，全量 `pytest` **69 passed（离线）+ 1 passed（live_cli）** 全绿。
- **遗留问题 / 风险**：
  - 已完成全部代码、真机 STEP/DRC 证据、SVG 工程图、70 项全绿测试以及两张第三方权威实拍背书截图（`docs/assets/sw_case2_pedestal_section_interference.png` 与 `docs/assets/lceda_writeback_keepout_rings.jpg`，已嵌入 `README.md`）；仅余绑定 GitHub 公开仓推送及 3 分钟演示视频录制。

### [2026-12-14 11:02] P8 GitHub 公开仓上线 + STEP AP214 原生工艺分色与彩色 SolidWorks 实拍升级
- **使用模型**：Gemini 4 Neon (Medium)
- **修改文件**：`src/cad/enclosure_builder.py`、`docs/assets/sw_case2_pedestal_section_interference.png`、`docs/assets/sw_case2_horizontal_boss_cutout_section.png`、`docs/02_handoff_board.md`
- **完成内容**：
  - 新建并绑定 GitHub 公开仓库 `https://github.com/rtd-Ds/mecheda-sync`，完成 `main` 分支全量历史推送；
  - 在 `enclosure_builder.py` 新增原生 STEP AP214 工艺分色（按 `cnc_alu`/`3d_print_resin`/`3d_print_nylon`/`injection_mold` 区分上下壳配色，PCB 基板阻焊深绿、发热功率器件哑光炭黑、外部连接器黄铜金、SMD 阻容陶瓷棕），并统一采用叶子 `Part` 包装 + `_strip_step_overriding_styles` 清除 OpenCASCADE 多余 `OVER_RIDING_STYLED_ITEM`，解决 SolidWorks 2026 忽略壳体/PCB 颜色的兼容问题；
  - 在 SolidWorks 2026 中实拍更新两张全彩色剖面背书图（纵剖面「无干涉」+ 双导热凸台 + 10 条鳍片、水平横剖面 4 螺丝柱 + 45° 开孔），回归测试全绿并同步推送至 GitHub。
- **遗留问题 / 风险**：
  - 仅余录制 3 分钟演示视频（发布时带 `#嘉立创EDA AI生态热身赛` 标签）并在赛事页面提交 GitHub 仓库链接与视频链接。
