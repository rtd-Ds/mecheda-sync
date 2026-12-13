# MechEDA-Sync 阶段二深度打磨施工蓝图（P9 供 Neon 执行）

> **规划定稿**：2026-12-13（Gemini 4 Carbon High 架构定型）  
> **执行模型建议**：`Gemini 4 Neon (Medium)` 或 `Orchestrator (Gemini 4 Neon High)`；每完成一个子阶段（`P9.1` ~ `P9.4`）运行 `.venv\Scripts\pytest.exe -v` 全绿后单独做一次真实 Git Commit，并更新 `docs/02_handoff_board.md`。  
> **接口真相源**：[`docs/01_interfaces_and_rules.md`](./01_interfaces_and_rules.md)（v1.5）、[`docs/04_sw_preferences.md`](./04_sw_preferences.md)

---

## 零、 全局回归红线（Neon 动刀前必读，踩中任意一条会导致现有 52 个测试挂掉）

1. **JSON Schema 严格封口（`additionalProperties: false`）**
   - `docs/schemas/shell_spec.schema.json` 所有层级均设了 `"additionalProperties": false`。往 `shell_spec.json` 增加任何字段前，**必须先在 `shell_spec.schema.json` 中将其声明为可选字段（不要加进 `required` 必填数组）**，否则旧测试的 fixture 会直接报 `ERR_SCHEMA_VALIDATION_FAILED`。
2. **`solve_thermal_network` 函数默认参数锁**
   - `tests/test_redteam_regressions.py::test_rt10_rt11_coupled_dual_source_thermal_65c_and_tcase_check` 直接调用 `solve_thermal_network(..., effective_conv_area_mm2=2500.0)` 断言双 `0.5W` 热源共享壳温精确等于 `65.0 °C`。**严禁修改 `formulas.py` 中 `solve_thermal_network` 的公式与默认参数 `2500.0`**；动态外壳表面积统一在 `engine.py` 的 `solve_enclosure()` 里算好后显式传参进去！
3. **`test_rt13` 塑料 `thermal_coupled` 上壳体积断言锁**
   - `tests/test_redteam_regressions.py` 第 194 行断言：默认测试板（无热源、`3d_print_resin`）在 `--goal thermal_coupled` 下 `upper_shell.step` 的 B-rep 体积 `< standard`。
   - **遵守方式**：仅当 `process == "cnc_alu"` **且** `heat_sources` 非空时才进入 `conduction_pedestal` 模式（向下长出导热凸台）；当 `heat_sources` 为空或为塑料工艺（`3d_print_*`）时，走 `convection_vents` 模式（在上壳顶面切散热百叶通槽，体积自然 `< standard`）。
4. **`test_rt12` 注塑直壁拔模角诚实 `fail` 断言锁**
   - `verifier.py::_measure_min_sidewall_draft_deg` 会扫描所有 `bb.max.Z - bb.min.Z >= 0.5` 且 `abs(normal.Z) < 0.5` 的平面取最小拔模角，在 `injection_mold` 下必须继续测得 `0.0°`（`A04/A05 = fail`）。新增的 45° 斜坡/倒角法向 `abs(normal.Z) = 0.707 >= 0.5` 不会被误判为侧壁，外竖直主壁保持垂直即可。
5. **OpenCASCADE（`build123d 0.14.0`）零崩溃建模铁律**
   - **严禁**在执行了连接器布尔挖孔（`lower - prism`）、止口布尔加减或法兰布尔并集**之后**，再去对壳体调用全局 `fillet()` / `chamfer()`——一旦开孔跨过圆角边或分型线，`BRepFilletAPI_MakeFillet` 极易抛 `StdFail_NotDone`！
   - 所有倒角/圆角/沉台一律按下方 `P9.1` 给出的**“毛坯期先行倒角 + 构造式喇叭口刀具布尔减法”**实现，保证 100% 拓扑稳健且导出 STL 严格满足 `A17`（单连通体、`boundary_edges == 0`、`non_manifold_edges == 0`、体积误差 `<= 0.5%`）。

---

## 一、 分阶段详细施工任务书

### 阶段 `P9.1`：3D 外壳工业级几何精修（消除 SolidWorks 剖面穿帮与积木盒感）

- **涉及文件**：
  - `docs/schemas/shell_spec.schema.json`
  - `src/solver/engine.py`
  - `src/cad/enclosure_builder.py`
  - `src/cad/verifier.py`
  - `tests/test_cad_polish.py`（新建）

- **具体改造清单**：
  1. **扩展 `shell_spec.schema.json`（全可选字段）**：
     - `enclosure.properties` 新增 `top_bottom_edge_finish`（`style`: `"fillet" | "chamfer" | "none"`, `size_mm`: `>= 0`）；
     - `cutouts.items.properties` 新增 `overmold_recess_mm`（`enabled`, `width_mm`, `height_mm`, `depth_mm`, `corner_radius_mm`）；
     - `thermal_solution.properties` 新增 `cooling_mode`（`"conduction_pedestal" | "convection_vents" | "passive"`）、`effective_conv_area_mm2`、`fin_groove_count`、`fin_groove_depth_mm`、`pedestals`（数组，含 `designator`、`center_cad_mm`、`width_mm`、`length_mm`、`protrusion_height_mm`、`bottom_z_mm`、`comp_top_z_mm`、`tim_compressed_mm`）；
     - 顶层 `properties` 新增可选 `"board_edge_slots": { "type": ["object", "null"], ... }`。
  2. **导热垫内顶凸台（Thermal Pedestal）+ 外顶盲槽鳍片（解决案例 2 剖面悬空穿帮）**：
     - 在 `engine.py` 中：当 `process == "cnc_alu"` 且存在热源时，设 `cooling_mode = "conduction_pedestal"`。在 `components` 中查找每个热源位号 `designator` 的 `bbox_2d_mm` 与顶面 `comp_top_z = board_t + height_mm`（若 `override` 中热源在板内存在，取其真实 CAD XY 中心与尺寸；凸台底面目标高度 `bottom_z_mm = comp_top_z + tim_compressed_mm`）。
     - 若原本的 `inner_z_max < max(bottom_z_mm)`，自动抬高 `inner_z_max`（同步更新 `outer_z_max`、`outer_h`、`outer_volume` 与 `top_z`），确保导热垫压缩厚度恒为 `tim_compressed_mm`（`25%` 压缩率，绝不压穿或悬空）！
     - 在 `enclosure_builder.py` 中：对每个 `pedestal`（当 `protrusion_height_mm = inner_z_max - bottom_z_mm >= 0.20`），用 `_rounded_box(ped_w, ped_l, protrusion_height_mm + 0.30, radius=1.0, z_min=bottom_z_mm)` 平移至 `(px, py)` 并入 `upper`（向上吃入顶壁 `0.30 mm` 确保布尔并集不留重合零厚面）；同时与非该热源的其他器件 `bbox_3d`（外扩 `0.4 mm` 安全盒）做布尔差集防呆，确保 `C03 == 0.000000 mm³`。
     - 在 `conduction_pedestal` 模式下，**不在上盖打穿通风孔**；若 `t_wall >= 1.5 mm`，可在上盖外顶面 `Z = outer_z_max` 向下切深 `0.50 mm`（剩余顶壁 `>= 1.0 mm`）的平行散热盲槽鳍片（`fin_groove_depth_mm = 0.5`），既增加散热面积又保持金属密封导热。
  3. **毛坯期顶/底外边缘圆角与 CNC 倒角**：
     - `lower` 毛坯生成竖边圆角 `_rounded_box` 后、**挖内腔前**，取最底面外环边 `bottom_face = lower.faces().sort_by(Axis.Z)[0]` 的 `bottom_face.outer_wire().edges()`：
       - `cnc_alu`：`chamfer(edges, length=eff_size)`（默认 `0.50 mm`）；
       - 塑料工艺：`fillet(edges, radius=eff_size)`（默认 `0.80 mm`）；
       - 保护阈值：`eff_size = min(size_mm, max(0.0, lower_h * 0.30), max(0.0, t_wall * 0.45))`，`< 0.15` 则跳过。
     - `upper` 毛坯在**挖内腔前**同样仅对最顶面 `upper.faces().sort_by(Axis.Z)[-1].outer_wire().edges()` 执行圆角/倒角。分型面 `Z == parting_z` 严禁倒外角。
  4. **构造式开孔 `45°` 引导喇叭口 + 插头胶壳避让沉台（Overmold Pocket）**：
     - 在 `_cutout_prism` 内直接把切割体升级为复合实体（`thru_prism + flare_frustum + optional_overmold_pocket`）：
       - 引导喇叭口：用两个平行截面 `Face` `loft` 出 `45°` 棱台/圆台，从外壁往外 `+0.2 mm`（尺寸 `+2*(chamfer + 0.2)`）过渡到外壁往内 `-chamfer`（尺寸等于 `cw × ch`）；
       - 插头沉台：当连接器前端未探出外壳外壁且 `t_wall >= 1.6 mm`（或 `plug_overmold_clearance_mm.reach_depth_mm` 需要减薄挡墙）时，在外壁侧并入单边外扩 `2.0 mm`、四角 `R1.0`、深度 `depth_mm = t_wall - max(1.0, min_feature)` 的圆角矩形沉台切割体；同步更新 `verifier.py` 中 `C06` 的 `recess` 计算（扣除 `overmold_recess_mm.depth_mm`）。
  5. **止口外腰线局部加厚（`local_rim_thickened`）+ 公止口顶端引导收口**：
     - 当 `split_lip.local_rim_thickened == True` 且 `rim_wall_thickness_mm > t_wall + 1e-6` 时：
       - **严禁向 `Z <= board_t` 内腔缩窄**！改为在分型面附近做单边外扩 `delta_out = (rim_wall_thickness_mm - t_wall)` 的外腰线凸缘环（下壳从 `parting_z - 2.2 mm` 按 45° `loft` 外扩至 `parting_z`，上壳从 `parting_z` 延伸 `1.6 mm` 后按 45° `loft` 收回主外壁），并将公母止口同步布置在该加厚壁厚带内，使内外止口实际几何壁厚均 `>= 0.80 mm`；
       - 公止口顶端 `0.30 mm` 高度段通过内外斜面收窄做出 `lip_lead_chamfer_mm` 装配引导倒角。
  6. **45° 直角三角斜肋加强筋（上下柱通用 + 近壁桥接）与 `board_edge_slot` 夹板卡槽**：
     - 将 `enclosure_builder.py` 原先悬空的矩形筋替换为真正的 45° 三角形斜肋（基于 `XZ` / `YZ` 平面直角三角形 `extrude` 厚度 `rib_t`，上壳柱从 `inner_z_max` 向下斜撑 `60%` 柱高，下壳柱在 `lower_boss_h >= 2.5 mm` 时从 `inner_z_min` 向上斜撑；若某方向距内壁 `< 2.5 mm`，将该方向肋长延伸至吃入侧壁 `0.3 mm` 桥接融合）。
     - 当 `datum_mode == "board_edge_slot"` 且 `screw_bosses == []` 时：在下壳四角/长边无开孔段（`Z ∈ [-1.0, 0.0]`）向内挑出 `0.8 mm` 托板台，在上壳 `Z ∈ [board_t + 0.05, board_t + 1.05]` 向内挑出 `0.8 mm` 压板台（预留 `0.05 mm` Z 向微隙确保 `C03 == 0.000000 mm³`）。

- **`P9.1` 验收门禁**：
  - 原有 52 条 `pytest` 100% 通过；
  - 新增 `tests/test_cad_polish.py` 验证：① 案例 2 上壳 B-rep 实测最低内顶凸台底面 Z 坐标精确等于 `comp_top_z + tim_compressed_mm`（误差 `< 0.01 mm`）且 `C03 == 0.0`；② 开孔喇叭口与沉台开启后 `A17` STL 仍为单连通 2-流形水密网格；③ `board_edge_slot` 无孔板生成真实上下夹板台阶且零干涉。

---

### 阶段 `P9.2`：动态面积热模型、Pareto 多方案权衡器（`mecheda explore`）与 Level 1 精细禁布回写

- **涉及文件**：
  - `docs/constraints_v1.json`（为各工艺补充可选参考字段 `hdt_temp_c` 与 `relative_cost_index`）
  - `src/solver/engine.py`、`src/solver/pareto.py`（新建）、`src/solver/__init__.py`
  - `src/eda/writeback.py`
  - `src/cli.py`、`src/mcp/server.py`、`src/runner.py`
  - `examples/case2_power_thermal/{case.yaml,case_override.yaml}`
  - `SKILL.md`
  - `tests/test_pareto_and_writeback.py`（新建）、`tests/test_mcp_server.py`

- **具体改造清单**：
  1. **动态外壳对流面积 + 树脂 HDT 热变形门禁 + 案例 2 真实 `3.5 W` 功率升级**：
     - 在 `engine.py` 计算 $A_{\text{conv}} = W_{\text{out}} L_{\text{out}} + 2(W_{\text{out}} + L_{\text{out}}) H_{\text{out}} + A_{\text{fins}}$ 传入 `solve_thermal_network(..., effective_conv_area_mm2=A_conv)`，并将 `A_conv` 记录到 `thermal_solution.effective_conv_area_mm2`。
     - 在 `constraints_v1.json` 的 `process_profiles` 中补充 `hdt_temp_c`（`3d_print_resin: 46.0`、`3d_print_nylon: 175.0`、`cnc_alu: 300.0`、`injection_mold: 95.0`）与 `relative_cost_index`（`1.0 / 1.8 / 4.2 / 1.5`）；当 `T_shell_outer > hdt_temp_c` 时，`D02` 同样判 `fail` 并在证据中注明超出材料 HDT 热变形温度！
     - 更新 `examples/case2_power_thermal/case_override.yaml`：将翻倍（2×）功率设为真实大功率工况 **`U1 = 2.00 W`、`Q1 = 1.50 W`（总功耗 `3.50 W`）**，并在 `case.yaml` 支持 `compare_baseline_process: 3d_print_resin` + `compare_baseline_goal: standard`。确认在 `cnc_alu` 下 `T_shell_outer <= 55.0 °C`、`max T_j <= 110.0 °C`（满足 `test_engineering_cases.py` 全部断言），而在基线 `3d_print_resin` 下 `T_j > 150 °C` & `T_shell > HDT 46 °C` 被明确否决，`report.md` 对比表直观展示降温幅度（`> 80 °C`）与否决原因！
  2. **实现 `src/solver/pareto.py` + CLI `mecheda explore` + MCP `mecheda_explore_pareto`**：
     - 遍历候选组合：`processes = ["3d_print_resin", "3d_print_nylon", "cnc_alu", "injection_mold"]` × `goals`（默认含 `standard`, `compact`, 若有热源加 `thermal_coupled`）× 可行 `datum_mode`；
     - 捕获每个候选的 `MechEDAError`（如 `compact -20%` 不可行）或规则 `fail`（如 `D01/D02` 热失效、`injection_mold` 直壁无拔模提示），生成结构化 `veto_log`（含 `candidate_id`、`process`、`goal`、`veto_rule_ids`、`reason`、`recommended_fix`）；
     - 对所有可行方案计算 4 维 Pareto 非支配前沿（体积最小、最高结温最低、公差半间隙 `G0` 最小、相对成本指数最低），输出 `pareto_report.json` 及可选 `--markdown` 决策报告；
     - 注册 CLI `mecheda explore` 与第 8 个 MCP 工具 `mecheda_explore_pareto`，并在 `runner.py` 生成的案例 `report.md` 中自动附带精简的 **《多工艺候选横评与 AI 否决修正台账》** 章节！
  3. **Level 1 精细化回写（螺丝柱防压碎禁布环 + 导热凸台投影框）**：
     - 在 `src/eda/writeback.py` 中（保留原有 `MECHEDA_L1_ENVELOPE` + `RULE` + `RULE_SELECTOR` 不变）：
       - 对每个 `screw_boss`：以孔中心生成半径 `r_ko = upper_od_mm / 2.0 + 0.80`（裁剪在板框内缩 `0.2 mm` 范围内）的正八边形闭合 `path`（`mil` 坐标）；
       - **零误报安全检查**：先用 Shapely 检查当前板上是否已有贴边连接器或原板器件与该圆环相交——若无器件相交，写入顶层禁摆件区 `REGION`（`id: f"MECHEDA_BOSS_KO_{hole_id}"`, `layerId: 1`, `regionType: "PROHIBIT"`, `prohibitType: ["COMPONENT"]`）；若有历史器件紧邻，则改为 `regionType: "CONSTRAINT"` 提示区，确保回写后实机 `lceda-pro` DRC 恒为 `0` 新增违规！
       - 对每个导热凸台 `pedestal`：写入 `id: f"MECHEDA_PED_{designator}"` 的 `CONSTRAINT` 区域（`name: f"MechEDA_ThermalPad_{designator}"`），在嘉立创 EDA 画布上清晰标出导热硅胶垫压接区。

- **`P9.2` 验收门禁**：
  - 全量 `pytest` 通过（含 MCP 8 工具列表与 `mecheda_explore_pareto` 内存+stdio 调用测试）；
  - 对案例 1、案例 2 运行 `mecheda explore` 能稳定复现预期否决链（如案例 2 否决树脂/尼龙被动散热并推荐 `cnc_alu` 导热凸台）。

---

### 阶段 `P9.3`：三大公开案例 `.eprj3` 真板化重铸 + `--live-cli` 真机 STEP 提取融合

- **涉及文件**：
  - `scripts/build_authentic_case_projects.py`（新建：基于官方 `.epcb2` 完整规范生成/校验真实多文档 `.eprj3`）
  - `examples/case{1_compact_mcu,2_power_thermal,3_can_flange}/project/**`
  - `src/eda/lceda_cli.py`、`src/eda/epcb2_parser.py`、`src/cad/enclosure_builder.py`、`src/cli.py`
  - `docs/evidence/case{1,2,3}_*/{report.md,case_summary.json}`

- **具体改造清单**：
  1. **重铸 `examples/case1~3` 为嘉立创 EDA 专业版可双击完美打开、真机 `DRC = 0` 的完整 `.eprj3` 工程**：
     - 对照 `docs/references/02_easyeda_api/easyeda-eprj3-format/example/eprj3-example` 与本机 `lceda-pro 4.1.126` 校验规则，补齐完整 `.eprj3` 工程索引（`boards` / `pcbs` / `config`）、`FOOTPRINT` 子文档（含真实 SMD/THT `PAD` 焊盘、顶层丝印外框 `POLY/LINE` layer 3、1 脚圆点标识）、`DEVICE` 子文档（含 `Height`、`Supplier Part` 立创商城 C 编号等属性）、`PCB` 主文档（含 `LAYER_PHYS` 1.6mm 物理叠层、`NET` 网络声明、绑定同一 `net` 连接焊盘中心的真实铜线 `LINE`、板名丝印文字）。
     - **真机双重验证（如沙箱限制则对单条 `lceda-pro` 命令申请 `BypassSandbox: true`）**：
       1. `lceda-pro format validate --file examples/<case>/project/pcb/PCB1.epcb2 --lenient` -> **`error = 0`**；
       2. 不带 `--skip-cli-verify` 执行 `mecheda run-case examples/<case>/case.yaml --out-dir out/<case> --update-evidence` -> 真机无头打开工程测得 **`drc_before = 0` 且回写后 `drc_after = 0`**，将仓库 `docs/evidence/case1~3/report.md` 全部刷成真机实证 **`status = committed`**！（注：`pytest` 自动化单测中仍保留 `skip_cli_verify=True` 以保证 CI/离线零依赖秒级跑完，另加带 `@pytest.mark.live_cli` 或自动探测的真机联调测试）。
  2. **补齐可选 `--live-cli` 真机 STEP 3D 包围盒提取与精细 PCBA 装配**：
     - 在 `src/eda/lceda_cli.py` 实现无头会话调用 `eda.pcb_ManufactureData.get3DFile('step')` 导出整板 PCBA STEP，并在 `mecheda extract --live-cli` 下结合运行时 `pcb_PrimitiveComponent.getAll()` / STEP 几何升级器件高度来源以消除 `estimated` 降级；
     - 在 `mecheda build-cad --pcba-step <exported.step>` 下支持将导出的真实精细 PCBA STEP 平移对齐至 `cad_origin_policy` 坐标系装入 `assembly_check.step`（默认不传时维持确定性组件包络建模，确保离线 100% 复现）。

---

### 阶段 `P9.4`：自动化矢量工程图（SVG）、README 视觉门面升级与 P8 最终收口

- **涉及文件**：
  - `src/cad/svg_drawing.py`（新建：纯 Python 确定性 SVG 矢量工程图生成器，零第三方重型绘图库依赖）
  - `src/runner.py`
  - `docs/evidence/case{1,2,3}_*/assets/*.svg`
  - `README.md`

- **具体改造清单**：
  1. **每次 `mecheda run-case` 自动生成 2 张高精度矢量工程图并嵌入 `report.md`**：
     - `enclosure_orthographic_section.svg`：**带工程尺寸标注的俯视图 + Z 向中心剖面图（Section A-A）**——清晰画出上下盖壁厚、外腰线阶梯止口扣合间隙、螺丝柱与 45° 斜肋夹持 PCB、连接器喇叭口倒角与插头沉台、以及（案例 2）**上壳导热凸台压紧蓝色导热硅胶垫直触 `U1/Q1` 芯片顶面**的完整物理链路！
     - `tolerance_and_pareto.svg`：**左侧 `C01` Worst-Case vs RSS 公差堆叠瀑布图**（不同颜色区分确定性安全余量 `G_safety`、螺钉浮动 `delta_float` 与入根号的随机项）+ **右侧多工艺候选体积/结温 Pareto 散点对比图（标出被否决红叉方案与选定绿星方案）**。
  2. **升级 `README.md` 门面**：
     - 顶部增加清晰定位徽标、赛事标签 `#嘉立创EDA AI生态热身赛`、Mermaid 双向闭环架构图；
     - 直接内嵌三大案例的 `enclosure_orthographic_section.svg` 与 `tolerance_and_pareto.svg` 预览，展示“改前被否决 vs 改后零干涉 0 DRC”硬核对比；
     - 补充 `mecheda explore`（8 工具 MCP）自然语言交互示例与 SolidWorks / 嘉立创 EDA 截图挂载位（`docs/assets/`）。

---

## 二、 Neon 执行顺序与窗口切分建议

为节省单窗口上下文并保持 Git Commit 颗粒度清晰真实，建议开 **2~3 个 `Gemini 4 Neon (Medium)` 窗口**依次推进：

1. **窗口 A（执行 `P9.1` + `P9.2`）**：纯 Python 内核升级（Schema 扩展 + `build123d` 6 项工业特征精修 + 动态面积热网络 + `mecheda explore` Pareto/否决日志 + Level 1 螺丝柱禁布环回写），每步跑通 `pytest` 后分两次 Commit（`feat(cad): ...` 与 `feat(solver,eda): ...`）。
2. **窗口 B（执行 `P9.3` + `P9.4`）**：重铸三大真板 `.eprj3` + 实机 `lceda-pro` 跑通 `drc_before=0 -> drc_after=0` 刷新 `committed` 证据 + `--live-cli` STEP 衔接 + 自动生成 SVG 工程剖面图/Pareto 图并升级 `README.md`，分两次 Commit。
3. **最后人工配合收官（原 `P8` 尾项）**：你在 SolidWorks 打开新生成的案例 2 `assembly_check.step` 截一张**导热凸台剖面 + 干涉检查「无干涉」同框图**、在嘉立创 EDA 客户端截一张**回写后带四个螺丝柱禁布环的 PCB 图**丢进 `docs/assets/`，绑定 GitHub 公开仓 `git push` 并按脚本录 3 分钟演示视频即可完美交卷！
