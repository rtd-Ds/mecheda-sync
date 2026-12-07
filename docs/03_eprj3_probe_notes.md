# P1 实测探查报告：本机环境、`lceda-pro` CLI 与 `.eprj3` 真实样本结构

> **探查时间**：2026-12-06
> **对应任务**：`docs/02_handoff_board.md` · **P1**
> **实测样本**：
> - 本地 `.eprj3` 工程：`C:\Users\Administrator\Documents\LCEDA-Pro\projects\BLDC_Controller\BLDC_Controller.eprj3`
> - 官方 3D 外壳示例：`C:\Users\Administrator\Documents\LCEDA-Pro\example-projects\示例工程_3D外壳设计.eprj2`

---

## 一、 本机环境实测结果

### 1.1 `lceda-pro` CLI 版本与运行特性
- **可执行路径**：`D:\lceda-pro\lceda-pro\lceda-pro.exe`（已在系统 `PATH` 中）
- **实测版本**：`4.1.126.e878aa07.837f8b`（构建日期 `2026-12-04`，从 `4.1.93` 升级而来，满足 `>= v4.1.70` CLI 要求）
- **当前运行模式**：`lceda-pro mode query` 返回 `HALF_OFFLINE`（支持 `mode switch` 在离线与半离线之间无缝切换）
- **本地端点**：`lceda-pro doctor` 返回 `endpoint: "JLCEDAProd96dc040"`
- **⚠️ Windows PowerShell 捕获输出铁律**（CLI 自带 `--help` 提示已实测确认）：
  - `lceda-pro.exe` 为 Windows GUI 子系统程序，直接写 `$x = & lceda-pro --help` 或 `> out.txt` 会得到**空输出**；
  - 必须使用管道 `lceda-pro.exe ... | Out-String`，或在 Python `subprocess.run(..., capture_output=True)` 中直接读取子进程标准输出，或使用 `Start-Process -Wait -RedirectStandardOutput`。
- **⚠️ 沙箱执行特征**：在受限沙箱中调用 `lceda-pro.exe` 会以退出码 `1` 静默退出，需以常规桌面进程/非沙箱模式执行。

### 1.2 `lceda-pro` CLI 核心子命令清单（`4.1.126` 实测）
| 命令 | 关键参数与实测行为 | MechEDA-Sync 用途 |
| :--- | :--- | :--- |
| `doctor` | 探测本地桥接服务与版本匹配度 | 环境自检门禁 |
| `open` | `--path <eprj/eprj2/eprj3/elib>`、`--headless <bool>`；`.eprj3` 支持磁盘与编辑器双向自动同步 | 无头打开工程提取特征/跑 DRC |
| `session list/close/abort` | 管理会话；无头探测结束后须执行 `session close --session <id> --destroy` 防止后台窗口堆积 | 会话生命周期回收 |
| `invoke` | `--session <id>`、`--code <str>` / `--code-file <path>`、`--args <json>`、`--ext-uuid`（默认 `eda`）、`--timeout <ms>` | 注入 JS 调用完整 `eda.*` 扩展 API |
| `doc api / external / format` | 支持 `--class-name`、`--method-name` 及 `4.1.126` 新增的 `--search <kw>` | 在线/离线查询权威 API 与文件格式 |
| `format validate` | `--file <path>`、`--lenient`、`--no-schema`、`--max-problems <n>`（`4.1.126` 新增） | 回写 `.epcb2`/`.esch2` 后、打开编辑器前做结构与 Schema 校验 |
| `mode query / switch` | 查询/切换 `offline` / `half_offline` | 离线纯本地跑通验证 |
| `--mcp stdio\|http` | 内置 MCP Server（`--host`/`--port`/`--token`/`--cors`） | 官方 EDA MCP 能力复用 |

### 1.3 ⚠️ 无头会话加载时序踩坑（实测发现）
通过 `lceda-pro open --headless true --path <xxx.eprj3>` 打开工程后，**不能立即调用 `pcb_*` API**，实测存在两级异步初始化时序：
1. **工程树异步水合**（实测约 `3.5s – 6s`）：`open` 返回后最初约 `2.5s` 内 `eda.dmt_Project.getReadyState()` 返回 `"notLoaded"`，随后经历 `"loading" -> "ready"`；且在 `"ready"` 刚就绪瞬间 `eda.dmt_Pcb.getAllPcbsInfo()` 仍可能短暂返回 `[]`，需轮询直到 `pcbCount > 0`。
2. **PCB 画布激活前置**：刚打开工程时活动标签页是 `Start Page`（`doctype: -1`），直接调用 `pcb_Layer.getStackup()` / `pcb_Drc.checkDetailed()` 会报错：
   `SYS_ApiError: 扩展 API 不可用：Error: 指定的主题消息在对应的画布内没有相关订阅`。
   必须先调用 `tabId = await eda.dmt_EditorControl.openDocument(pcbUuid)` 并等待 `await eda.dmt_EditorControl.waitForDocumentReady(tabId)` 后，再调用 `pcb_*` 画布接口。

### 1.4 Python 与 `build123d` 环境状况
- 系统 `PATH` 中的 `python.exe` / `python3.exe` 均为 Microsoft Store 占位存根（无法直接运行）。
- 本机检测到的两个可用 Python 解释器均为第三方工具内嵌环境：
  - `C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe`（`Python 3.13.14`，仅装有 `numpy 2.5.4`）
  - `C:\Users\Administrator\AppData\Local\Programs\CrossPet\python\python.exe`（`Python 3.13.13`）
- **缺失项**：本机当前**尚未安装** `build123d`、`OCP`（OpenCASCADE）、`shapely`、`trimesh`、`scipy`、`mcp`。
- **P5 建仓行动项**：立项审核通过进入 P5 时，需为项目创建独立虚拟环境 `.venv`（需验证 `build123d` / `cadquery-ocp` 在 Windows 下对 Python 3.12 vs 3.13 的预编译 wheel 支持度，优先选用有稳定 `OCP` wheel 的 Python 版本）并冻结 `pyproject.toml`。

---

## 二、 `.eprj3` 文件夹结构与 `.epcb2` 真实文件解剖

### 2.1 `.eprj3` 目录组织（以 `BLDC_Controller` 为例）
```text
BLDC_Controller/
├── BLDC_Controller.eprj3         # JSON 索引（format:"folder", profile.boards/schematics/sheets/pcbs/panels, config）
├── eprj3-intro.md                # 格式自述文档
├── sch/Schematic1/
│   ├── P1_MCU_Core.esch2 ...     # 原理图分页源码
│   └── Schematic1.ecfg           # 原理图规则与配置
├── pcb/
│   └── PCB1.epcb2                # PCB 源码（单文件 1.80 MB，5765 行）
└── panel/
    └── Panel1.epan2              # 拼板源码
```

### 2.2 `.epcb2` 核心格式真相（实测勘误）
1. **单 `.epcb2` 内嵌多文档流**：`PCB1.epcb2` 并非只含一个 `PCB` 文档，而是由 `DOCHEAD` 分段串联了工程引用的全部库快照与 PCB 文档：
   - 实测统计：`39` 个 `SYMBOL` + `30` 个 `FOOTPRINT` + `39` 个 `DEVICE` + `1` 个 `PCB`（从第 3923 行起，共 1843 条记录）。
   - 解析器**不得**整文件无区分读取 `COMPONENT`/`ATTR`，必须按 `DOCHEAD.docType == "PCB"` 分段，或通过 `ATTR.value` 中的 `Footprint` / `Device` UUID 关联到对应 `FOOTPRINT` / `DEVICE` 子文档。
2. **日志格式与最终一致性**：每行格式为 `{outer JSON}||{inner JSON}|`，以 `(type, id)` 为主键取最大 `ticket`；内层为 `""` 表示原子删除。
3. **单位陷阱（极其关键）**：
   - `PCB` / `FOOTPRINT` 内图元坐标、线宽、孔径、组件 `x/y` 均为 **`mil`**（`1 mil = 0.0254 mm`），角度为逆时针为正的角度制；
   - **例外 1**：`D3_ATTRIBUTE.substrateHeight` 直接存 **`mm`**（如 `1.6`），不乘除 10；
   - **例外 2**：`.epcb2` 磁盘上的 `RULE.ruleContext` 内部数值使用 **`10 mil`（`0.254 mm`）内部单位**（`unit` 字段仅控 UI 显示）；而通过运行时 API `eda.pcb_Drc.getCurrentRuleConfiguration()` 读取到的 `config` 数值已换算为 **`mm`**！
4. **`format validate` 注意事项**：对编辑器早期版本（如 `4.1.93`）保存的 `PCB1.epcb2` 运行严格模式 `format validate` 会报 5 处 `PREFERENCE` / `PRIMITIVE` UI 显示字段缺失（`SCHEMA_REQUIRED`），需传 `--lenient` 将其降级为警告，以便专注检查真正破坏数据的结构错误。

---

## 三、 四大核心工程对象实测字段映射

### 3.1 板框（Board Outline）与安装孔（Mounting Holes）
- **磁盘 `.epcb2` 实测**：
  - `BLDC_Controller` 的板框是一条 `type: "POLY"`、`layerId: 11`（`OUTLINE`）的闭合折线：
    `{"layerId": 11, "width": 10, "polyType": "NORMAL", "path": [0, 0, "L", 0, 3800, 5200, 3800, 5200, 0, 0, 0]}`（即 `5200 x 3800 mil` = `132.08 x 96.52 mm`）。
  - 注：`doc format TPcbBoard` 中也定义了固定单例 `type: "BOARD"`（`id: "BOARD"`），解析时需同时兼容 `BOARD` 单例与 `layerId == 11` 的 `POLY`/`LINE`/`ARC` 闭合外框。
  - 安装孔/槽在 `BLDC_Controller` 中表现为 4 个 `layerId: 12`（`MULTI`）的圆形 `FILL`（挖槽区域），以及常规通孔 `PAD`（`hole` + `plated: 0|1`）。
- **运行时导出实测（推荐互补）**：
  - `eda.pcb_ManufactureData.getIdxFile()` 导出的 IDXv4.5 XML（`GlobalUnitLength: UNIT_MM`）已将板框直接归一化为 `mm` 坐标点与 `BOARD_AREA_RIGID` 实体，非金属化铣槽导出为 `HOLE_NONPLATED_MILLED`，并包含完整 `LAYER_STACKUP`（如 `BLDC_Controller` 总板厚 `1.600 mm` = `62.994 mil`，含 FR4 介质 `59.449 mil` + 顶底层铜箔各约 `1.378 mil` + 阻焊）。

### 3.2 ⚠️ 器件 3D 包围盒（`model3DBBox` 重大勘误）
**实测结论**：无论是 `.epcb2` 源码记录，还是 `lceda-pro` 运行时 `IPCB_PrimitiveComponent` API，**均不存在名为 `model3DBBox` 的现成字段**！

具体实测差异如下：
1. **磁盘 `.epcb2` `COMPONENT` 局限**：`COMPONENT.attrs` 中往往**不包含** `3D Model` 与 `3D Model Transform`（这些属性存放在库元数据/线上解析层，例如 `BLDC_Controller` 磁盘文件中 `has_3d_in_comp = 0`）。
2. **运行时 API `eda.pcb_PrimitiveComponent.getAll()` 可读信息**：
   - 坐标与姿态：`getState_X()`、`getState_Y()`（`mil`）、`getState_Rotation()`（度）、`getState_Layer()`（`1`=Top / `2`=Bottom）；
   - 2D 外接框：`await eda.pcb_Primitive.getPrimitivesBBox([pid])` 返回 `{ minX, minY, maxX, maxY }`（`mil`）；
   - 3D 关联与属性：`getState_Model3D()` 返回 `{ libraryUuid, uuid, name }`；`getState_OtherProperty()` 返回字典，含：
     - `"3D Model Title"`（常含封装标称长宽高，如 `LQFP-112_L20.0-W20.0-H1.6-P0.65-LS22.0-BL`、`C0805_L2.0-W1.3-H1.3`）
     - `"3D Model Transform"`（9 元字符串 `"sizeX,sizeY,sizeZ,rotZ,rotX,rotY,offX,offY,offZ"`，如 `"866.14,866.14,0,0,0,0,-0.007,0.003,0"`；其中 `sizeZ == 0` 表示高度自动适配绑定的 STEP 模型，并非真的 0 高度！）
     - `"Height - Seated (Max)"` / `"Height"`（部分器件有值如 `BZ1: "9.5mm"`、`C1: "10.5mm"`，大量器件如 `U1`、`C10` 为 `null`/缺失）
     - `"Operating Temperature"`（如 `"-30℃~+85℃"`）、`"Mounting Type"`（如 `"插件"`）、`"Supplier Part"`（立创编号如 `"C717591"`，在 `DEVICE.META.attributes` 中）。
3. **3D 高度与精确实体包围盒的确定性兜底方案（P2 Schema 必须采纳）**：
   - **一级真相源（精确 CAD BBox）**：调用 `eda.pcb_ManufactureData.get3DFile('board', 'step', ['Component Model'], 'Outfit', true)` 导出包含全部元件模型的装配体 `.step`（实测 `BLDC_Controller` 成功导出 `39.5 MB` STEP，含全部 `PRODUCT('<Designator>~...')` 节点），由 Python `build123d` / `OCP` 解析每个器件实例的精确 3D 世界坐标包围盒 `(xmin, ymin, zmin, xmax, ymax, zmax)`（`mm`）。
   - **二级轻量源（无 STEP 或快算降级）**：依次按 `otherProps["Height - Seated (Max)" / "Height"]` → `3D Model Transform` 的 `sizeZ`（若 `> 0`）→ `3D Model Title` 正则解析 `-H<num>` → 封装类型默认值（标记 `height_source: "estimated"` 供校验降级提示）。

### 3.3 限高区与区域约束（`REGION` & `HEIGHT` Rule）
1. **区域图元（`TYPE: "REGION"` / `PCB_PrimitiveRegion`）**：
   - `layerId`：所属层（`1`=Top / `2`=Bottom / `12`=Multi 等）；
   - `ruleType`（格式文档为 `prohibitType`）：数组 `Array<EPCB_PrimitiveRegionRuleType>`，其中 `2=NO_COMPONENTS`、`5=NO_WIRES`、`6=NO_FILLS`、`7=NO_POURS`、`8=NO_INNER_ELECTRICAL_LAYERS`、`9=FOLLOW_REGION_RULE`（约束区域）；
   - `regionName` / `name`：区域名称；
   - `complexPolygon` / `path`：复杂多边形（外框 + 内洞）。
2. **高度规则（`ERuleType.HEIGHT`）**：
   - 磁盘记录：`{"type":"RULE","id":"[\"RULE\",\"HEIGHT\",\"height\"]"}||{"ruleState":"DEFAULT","ruleContext":{"unit":"mm","maxHeight":0}}|`
   - 运行时配置：`eda.pcb_Drc.getCurrentRuleConfiguration()` 下 `config.Physics.Height.height.form.maxHeight`（单位 `mm`）；
   - 区域绑定：通过 `RULE_SELECTOR`（`ruleSelect: ["REGION", regionId]`）及 `eda.pcb_Drc.getRegionRules()` / `overwriteRegionRules()` 绑定到具体 `REGION`。
3. **DRC 详细检查**：`eda.pcb_Drc.checkDetailed({ includeGroups: true })`（`v4.1.93+` 新增）直接返回结构化违规数组 `violations` 与分类计数 `groups`，可作为 Level 1/Level 2 回写后的自动化闭环门禁。

### 3.4 原生 3D 外壳相关对象（供参考/兼容导出）
- 嘉立创原生 3D 外壳采用 `SHELL`（`T&B`/`DRAWER`/`CLAM`）、`CREASE`、`SHELL_ENTITY`、`BOSS` 图元及 `layerId: 53/54/55`（`3D_SHELL_OUTLINE` / `3D_SHELL_TOP` / `3D_SHELL_BOTTOM`），支持 `eda.pcb_ManufactureData.get3DShellFile(name, 'stl'|'step'|'obj')`。
- 按 `AGENTS.md` 铁律，MechEDA-Sync 的参数化外壳建模统一由 `build123d` 完成并按单件分别导出 `upper_shell.stl`、`lower_shell.stl` 与装配体 `assembly_check.step`，不依赖嘉立创内置 3D 外壳层进行复杂公差与热柱建模。

---

## 四、 对 P2（冻结 Schema 与规则库）的直接输入建议

1. **`board_features.json` 必须包含的真实字段口径**：
   - 全局长度单位统一转换为 **`mm`**（标注原 `mil` 坐标或由 IDX/STEP 直接提取的 `mm`）。
   - `board_outline` 需同时记录外轮廓闭合多边形、板厚（来自 `pcb_Layer.getStackup()`）与 `mounting_holes`（区分 `FILL` 铣槽与 `PAD` 金属化/非金属化孔）。
   - 每个 `component` 增加 `height_source`（`"step_bbox" | "property" | "title_regex" | "estimated"`）与 `bbox_3d_mm`（`[xmin, ymin, zmin, xmax, ymax, zmax]`），彻底解决 `.epcb2` 缺少 `model3DBBox` 的问题。
   - `keepout_regions` 保留 `region_id`、`name`、`layer_id`、`rule_types`（含 `FOLLOW_REGION_RULE`）、`max_height_mm`（如有 `HEIGHT` 规则绑定）及 `polygon_mm`。
2. **`src/eda` CLI 封装器设计要点**：
   - 封装 `open_project_and_activate_pcb()`：自动轮询 `dmt_Project.getReadyState() == "ready"` + `getAllPcbsInfo()` 非空 → `openDocument(pcbUuid)` → `waitForDocumentReady(tabId)`，并在 `finally` 中保证 `session close --destroy`。
   - 所有 `.eprj3` 磁盘回写前必须通过 `lceda-pro format validate --file ... --lenient` 门禁。
