# MechEDA-Sync

> 基于嘉立创 EDA 专业版（`.eprj3` / `lceda-pro` CLI）与开源 OpenCASCADE 内核（`build123d`）的板壳机电热双向协同求解器。

## 核心特性

- **确定性内核（零幻觉）**：几何量测、三维布尔干涉体积、分基准公差堆叠（Worst-Case & RSS）、热阻网络、规则门禁与原生 DRC 校验全部由 Python 确定性工具与 `lceda-pro` CLI 执行。
- **两层工具形态**：
  - **纯离线 CLI**：`mecheda extract / solve / build-cad / verify / writeback`，不依赖任何云端大模型即可完成端到端闭环；
  - **生态接入层**：标准 MCP Server 与 `SKILL.md`（对齐嘉立创 `easyeda-*-skill` 范式）。
- **分工艺约束与单件导出**：支持 `3d_print_resin`、`3d_print_nylon`、`cnc_alu`、`injection_mold` 四套工艺配置，自动分别导出单件下单级 `upper_shell.stl` / `lower_shell.stl` 与装配校验文件 `assembly_check.step`。
- **`.eprj3` 安全分层回写**：自动依据板卡布线状态分流 Level 1（零 DRC 风险回写）与 Level 2（布局平移或授权 Rip-up），防止已布线板 DRC 爆炸。

## 快速开始（Python 3.12 + `uv`）

```powershell
# 1. 创建独立 Python 3.12 虚拟环境
uv venv --python 3.12 .venv

# 2. 安装项目与开发依赖
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"

# 3. 运行自动化测试（含 build123d STEP 导出与三维布尔干涉体积校验）
.venv\Scripts\pytest.exe

# 4. 查看 CLI 帮助
.venv\Scripts\mecheda.exe --help
```

## 目录结构

```text
mecheda-sync/
├── AGENTS.md                       # 工程总规约
├── SKILL.md                        # Agent Skill 声明与四段式调用契约
├── pyproject.toml                  # 包配置与 mecheda CLI 入口
├── docs/
│   ├── 01_interfaces_and_rules.md  # 接口契约、公差模型与异常码真相源
│   ├── 02_handoff_board.md         # 阶段进度与交接看板
│   ├── 03_eprj3_probe_notes.md     # lceda-pro CLI 与真实 .eprj3 探查记录
│   ├── 04_sw_preferences.md        # SolidWorks 个人画壳结构参数默认预设
│   ├── constraints_v1.json         # 29 条可机算工程规则与 4 套工艺配置
│   └── schemas/                    # 冻结 JSON Schema
├── src/                            # 映射为 Python 包 `mecheda`
│   ├── errors.py                   # 标准 ERR_* / WARN_* 异常码与诊断结构
│   ├── cli.py                      # 离线确定性 CLI 入口
│   ├── eda/                        # .eprj3 提取、分层安全回写与 lceda-pro 封装
│   ├── cad/                        # build123d 参数化壳体、STL/STEP 导出与干涉检测
│   ├── solver/                     # 分基准公差链、热阻网络、规则门禁与 Pareto 求解
│   └── mcp/                        # 标准 MCP Server 封装
└── tests/                          # 单元测试、几何冒烟与异常拦截验证集
```
