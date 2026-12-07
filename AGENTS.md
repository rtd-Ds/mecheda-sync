# MechEDA-Sync 工作区工程总规约（AGENTS.md）

> **项目名称**：MechEDA-Sync — 基于 `.eprj3` 与 `lceda-pro` CLI 的板壳机电热双向协同求解器
> **参赛赛道**：嘉立创 AI 硬件工具生态赛道（截稿：2027-02-12）
> **工作区定位**：多窗口协同共享底座。任何新开窗口开始工作前，请先阅读本文件与 `docs/02_handoff_board.md`。

---

## 一、 核心铁律（所有窗口必须遵守）

1. **赛程与 Git 纪律**
   - 立项审核通过前，**仅维护规划文档、接口契约、约束字典与技术调研笔记**，不提前堆积业务源码或伪造 Git 历史。
   - 立项审核通过后，再执行 `git init` 初始化全新公开仓库，并从 Day 1 起保持真实、连续的阶段性 Commit。
2. **数值与语义分离（零幻觉原则）**
   - 几何量测、布尔干涉体积、公差堆叠（Worst-Case & RSS）、热阻网络、DRC/DFM 解析**必须由确定性 Python 工具或 `lceda-pro` CLI 产出**。
   - 大模型只负责：需求/自然语言解析、对照 `rule_id` 解释结果、多方案取舍报告撰写、以及多模态图像复核。**严禁模型心算小数、开方或尺寸累加。**
3. **两层工具形态（离线兜底 + 生态接入）**
   - **内核层（纯离线确定性 CLI）**：`mecheda extract / solve / build-cad / verify / writeback`，不依赖任何云端模型即可 100% 跑通三大案例并输出 JSON/Markdown 报告。
   - **生态层（标准 MCP Server + `SKILL.md`）**：将核心命令封装为标准 MCP 工具与 Skill，天然兼容 Gemini / Claude / DeepSeek 等多模型，对齐嘉立创官方 `easyeda-*-skill` 范式。
4. **单位、材料与工艺隔离**
   - 全项目统一使用标准单位：`mm`、`℃`、`K/W`、`A`（禁止 `mil` 与 `mm` 混用；引用工艺原文 `mil` 时必须换算为 `mm`）。
   - `3d_print_resin`（光敏树脂样机）、`3d_print_nylon`（SLS 尼龙）、`cnc_alu`（铝合金）、`injection_mold`（注塑量产）按工艺开关分别加载几何规则与材料许用值（如树脂允许应变远低于注塑 ABS/PC）。
   - **嘉立创 3D 打印下单规范**：自动分别导出单文件单模型 `upper_shell.stl`、`lower_shell.stl`，装配体另行导出 `assembly_check.step`，禁止多零件合在一个 STL 中。
5. **建模内核单一真相源（不写 SolidWorks COM 建模代码）**
   - 100% 参数化外壳生成统一由开源 `build123d`（OpenCASCADE）完成，保证评委零商业软件依赖复现。
   - 本机 SolidWorks 仅用于打开生成的 `.step` 装配体做第三方权威【干涉检查 = 0.00 mm³】与剖面渲染背书，不维护双套参数化建模代码。
6. **多窗口目录隔离（防冲突）**
   - `docs/`：跨窗口共享真相源（立项基准、接口契约、约束表、交接看板）。改接口必须先改 `docs/01_interfaces_and_rules.md`。
   - `src/eda/`（审核通过后启用）：`.eprj3` 解析/分层安全回写、`lceda-pro` CLI 封装与原生 DRC 闭环。
   - `src/cad/`（审核通过后启用）：`build123d` 参数化壳体生成、单件 STL + 装配 STEP 导出、3D 干涉检测。
   - `src/solver/`（审核通过后启用）：分基准公差链、热阻网络、约束门禁、Pareto 多方案求解与三方自洽校验。
   - `src/mcp/`（审核通过后启用）：标准 MCP Server 与 `SKILL.md` 封装。
   - `examples/` & `tests/`（审核通过后启用）：三大可复现工程案例与自动化测试。
7. **窗口收尾动作**
   - 每次在一个窗口完成阶段性任务，结束前务必更新 `docs/02_handoff_board.md` 中的进度、遗留项和下一个窗口的接手建议。

---

## 二、 Antigravity 多窗口省额度分工建议

- **日常对话 / 查资料 / 跑 CLI / 清洗配置 / 写文档**：`Gemini 4 Hydrogen (Medium / Low)`
- **跨文件常规开发与联调**：`Orchestrator (Gemini 4 Neon High)` 或 `Gemini 4 Neon (Medium)`
- **跨池 Code Review / 常规模块重构**：`Claude Sonnet 5.5 (Medium)`（利用独立 Claude 额度池）
- **总架构定型 / 核心几何与热算法 / 疑难 Debug**：`Gemini 4 Carbon` 或 `Claude Opus 5.5`（解决后立即切回轻量模型）
