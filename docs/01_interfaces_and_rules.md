# 接口契约与工程约束设计规范（v1.5 · 工业级几何精修与 Pareto 扩展版）

> **多窗口协同铁律**：跨模块数据格式与物理公式以此文件为唯一真相源（Single Source of Truth）。修改任何字段前，需先同步更新此文档并在 `02_handoff_board.md` 留痕。

---

## 一、 两层架构与模块间数据流

```text
                       [大模型 / Agent（可选，经 MCP Server + SKILL.md 接入）]
                                              │
                                              ▼
[.eprj3 工程] ──▶ (src/eda) ──▶ board_features.json ──▶ (src/solver) ──▶ pareto_plans.json
     ▲                                                         │                │
     │  (分层安全回写 + lceda-pro 原生 DRC)                      ▼                ▼
     └─────────────────────── selected_plan.json ◀────── 人工/AI 选定     (src/cad: build123d)
                                                                                │
                                                                                ▼
                                                           upper_shell.stl / lower_shell.stl（下单级单件）
                                                           assembly_check.step + interference_report.json
```

### 核心数据对象（P2 已基于 P1 实测结果冻结）
1. `board_features.json`（**精确 JSON Schema 已冻结**：见 `docs/schemas/board_features.schema.json`，`schema_version: "1.0.0"`）：
   - 全量单位归一化为 `mm` / `deg` / `°C` / `W` / `A`（同步记录 `source.extraction_modes` 与 `coordinate_system` 基准）；
   - `board`：板框闭合多边形（兼容 `.epcb2` `BOARD`/`POLY` layer 11 与 IDX `BOARD_AREA_RIGID`）、圆弧/内槽、真实堆叠板厚（`pcb_Layer.getStackup()`）与分板边类型（`routed` / `vcut` / `stamp_hole`）；
   - `mounting_holes`：安装孔与定位销孔（区分 `epcb2_pad` 与 `epcb2_fill_multi` 铣槽，标明 `plated` 与 `role`）；
   - `components`：器件坐标、2D 外接框与**多源 3D 包围盒** `bbox_3d_mm` + `height_source`（`"step_bbox" | "property" | "transform_size_z" | "title_regex" | "estimated"`，已彻底修正 P1 发现的 `.epcb2` 无 `model3DBBox` 勘误），以及立创商城编号 `lcsc_part` 与热参数 `thermal`；
   - `connectors`：侧/顶外部连接器的 `access_face`、`mating_direction`、开孔轮廓、探出量与本体公差 `conn_half_width_tol_mm`；
   - `keepout_regions`：板内 `REGION`（含 `FOLLOW_REGION_RULE`）及绑定的 `ERuleType.HEIGHT` 限高值 `max_height_mm`；
   - `routing_state`：布线状态（`is_routed`、走线/过孔/铺铜计数、基线 DRC 错误数与大电流网络列表），用于自动分流 Level 1 / Level 2 安全回写。
2. `shell_spec.json`：选定工艺（`3d_print_resin` / `3d_print_nylon` / `cnc_alu` / `injection_mold`，对应 `docs/constraints_v1.json` 中 `process_profiles`）、定位基准模式（`screw_clearance_hole` / `locating_pin` / `board_edge_slot`）、主壁厚、止口参数、公差堆叠结果（Worst-Case & RSS）、开孔尺寸与倒角、热柱/散热格栅参数。
3. `rule_check_report.json`：按 `docs/constraints_v1.json` 的 `rule_id` 逐条输出 `verdict (pass | fail | undetermined | na)`、`measured`、`threshold`、`unit`、`gap`、`evidence`、`severity (blocker | error | warning | info)`，并沉淀 AI 否决修正日志与三方自洽校验（`E09`）。

---

## 二、 `.eprj3` 反向回写安全分层（防已布线板 DRC 爆炸）

禁止对已布铜线的 `.eprj3` 盲目平移器件导致断线/短路 DRC 爆炸，反向回写必须明确分两层执行：

1. **Level 1 · 零 DRC 风险安全回写（全阶段通用）**
   - 板框轮廓更新（`BoardOutline`）、安装孔坐标同步、三维区域限高规则（`RegionRule` / `Keepout`）写入、GND 散热过孔阵列增补与重铺铜。
2. **Level 2 · 接口重排与极限缩体闭环（按板卡状态分流）**
   - **布局阶段（Placement / 未布铜线）**：自动移动连接器与受限器件、更新板框/安装孔/限高区，调用 `lceda-pro` 跑通原生 DRC **0 错误**。
   - **已布线改版阶段**：先自动拆掉受移动接口影响的局部扇出走线（Rip-up，消除短路 DRC），再更新封装坐标/板框/限高区并输出重布线引导（或触发自动布线）。

---

## 三、 约束规则库审计与清洗准则（基于 DeepSeek `rules.json` 修正）

将原始 67 条规则收敛为 **29 条可 100% 机算的核心板壳机电热判据（已落盘为 `docs/constraints_v1.json`，含 4 套工艺配置 `process_profiles`、3 套分基准公差模型 `tolerance_datum_models` 与剥离清单 `deprecated_or_delegated`）**，并强制落地以下 5 项工程勘误：

1. **修正 `C01` 公差堆叠：消除双基准重复计算与 RSS 混用**（详见第四节精确公式）
   - 严禁把“定位柱公差”和“壳体内腔尺寸公差”同时塞入同一条尺寸链。
   - 严禁把“人工装配预留间隙”塞进 RSS 均方根 $\sqrt{\sum \sigma_i^2}$ 里开方。
2. **修正 `A19` 卡扣悬臂梁：按工艺材料绑定允许应变**
   - 废除原表错误的 `≤ 0.5 × 梁长`。
   - 悬臂梁最大允许挠度：等截面 $y_{\max} = \frac{2 \varepsilon_{\text{allow}} L^2}{3 t} \approx 0.67 \frac{\varepsilon_{\text{allow}} L^2}{t}$；根部到顶端线性减薄至 $t/2$ 的变截面卡扣系数可放宽至 $1.09 \frac{\varepsilon_{\text{allow}} L^2}{t}$。
   - **材料许用应变 $\varepsilon_{\text{allow}}$ 强制绑定工艺**：
     - `3d_print_resin`（嘉立创光敏树脂，脆性大、易蠕变）：$\varepsilon_{\text{allow}} \le 0.8\%\text{–}1.2\%$，**默认推荐改用螺丝柱固定**，若强制使用卡扣须校验超限并报警；
     - `3d_print_nylon`（SLS PA12 尼龙）：$\varepsilon_{\text{allow}} \approx 3.0\%\text{–}4.0\%$；
     - `injection_mold`（ABS / PC）：$\varepsilon_{\text{allow}} \approx 1.5\%\text{–}2.5\%$。
3. **修正 `B09` 器件到板边距离**
   - 原值 `≥ 3 mm` 会误杀“极限缩体 20%”小板；改为常规铣削板边 `≥ 0.3–0.5 mm`，仅 V-cut 分板边保留 `≥ 1.5–3.0 mm`。
4. **按制造工艺分层触发 + 嘉立创 3D 打印单件导出规范**
   - 仅当 `process == "injection_mold"` 时激活拔模角（`A04/A05`）、倒扣（`A15`）、单一脱模方向（`A20`）与注塑壁厚（`A01`）；`3d_print_*` 激活 `A02/A17/C02` 及**单文件单模型 STL 拆件导出校验**。
5. **统一单位并剥离低性价比 PCB 光栅检查**
   - 修正 `E07`（mil/mm 混用）、`E02`（`%`/`℃` 混淆）、`E06`（`A`/线宽混淆）。
   - 网格铺铜/残铜率均匀性（`B05/B07/B08`）等底层光栅级检查交由 `lceda-pro` 原生 DRC 与嘉立创 DFM 兜底，不在 Python 中重复造轮子。

---

## 四、 已校核的核心公差堆叠模型（`C01` 修正版）

单边开孔设计间隙公式：
$$G_0 = G_{\text{safety}} + \Delta_{\text{stackup}}$$
其中 $G_{\text{safety}}$ 为确定性装配安全间隙（如 $0.20\text{ mm}$，**不参与 RSS 开方**），$\Delta_{\text{stackup}}$ 按 **PCB 定位基准模式** 分别计算：

### 模式 A：螺丝通孔定位（最常见，无专用紧配定位销）
单边随机/浮动误差环节（以嘉立创光敏树脂 $\le 100\text{ mm}$ 为例）：
1. 壳体开孔相对螺丝柱基准的位置与尺寸综合公差 $\Delta_{\text{cutout}}$：$\pm 0.20\text{ mm}$（尼龙取 $\pm 0.30\text{ mm}$）
2. PCB 螺钉与过孔单边浮动量 $\Delta_{\text{float}}$（如 M3 螺钉配 $\varnothing 3.2\text{ mm}$ 孔）：$\pm 0.10\text{–}0.15\text{ mm}$（属于确定性浮动，Worst-Case 直接叠加；RSS 中亦**必须作为确定性项移出开方项**，严禁放入平方和或按均匀分布折算）
3. PCB 钻孔与焊盘相对位置 + SMT 贴装偏移 $\Delta_{\text{smt}}$：$\pm 0.08\text{–}0.10\text{ mm}$
4. 连接器本体半宽制造公差 $\Delta_{\text{conn}}$（规格书）：$\pm 0.08\text{–}0.10\text{ mm}$

### 模式 B：专用定位销/定位柱紧配定位
- 取消 $\Delta_{\text{float}}$ 螺钉大旷量，替换为定位销配合间隙 $\Delta_{\text{pin}}$（$\pm 0.05\text{–}0.10\text{ mm}$），其余环节同模式 A（**绝不重复叠加壳体内腔尺寸公差**）。

### 模式 C：板边卡槽/内腔限位定位（无螺丝定位基准）
- 以壳体内腔壁为基准，计入 PCB 铣边外框公差（$\pm 0.10\text{–}0.15\text{ mm}$）+ 壳体内腔至开孔位置公差（$\pm 0.20\text{ mm}$）+ SMT 贴装与连接器本体公差（**绝不重复叠加定位柱公差**）。

*报告输出要求*：代码自动同时输出 **Worst-Case（保证零干涉承诺）** 与 **RSS（统计紧凑方案）** 双口径结果，供多方案权衡使用。

### 4.2 `A19` 边界保护与 `D01`–`D03` 热阻/压缩率量纲契约（`src/solver` 黄金铁律）

1. **`A19` 卡扣输入校验 vs `fail` 判定与浮点边界**：
   - **非法输入拦截**：`L_mm <= 0`、`t_root_mm <= 0`、`y_actual_mm < 0`、任意非有限数（`NaN`/`Inf`）或非法截面系数 `k`（仅允许 `0.67` 等截面 / `1.09` 线性减薄至 $t/2$）→ 必须抛出参数异常或 `ERR_PROCESS_CONSTRAINT_BLOCKER`，严禁除零或算出负数。
   - **超限判 `fail`（非异常）**：合法输入下若 `y_actual_mm > y_allow_mm + 1e-9`（负余量），规则结论判定为 `verdict = "fail"`；若 `y_actual_mm <= y_allow_mm + 1e-9`（含容差边界）判定为 `pass`。
   - **光敏树脂附加告警**：当 `process == "3d_print_resin"` 且采用卡扣（`emit_warning_if_used == true`）时，即使挠度未超限也必须输出告警并推荐改用螺丝柱。
2. **热阻网络（`D01` / `D02`）SI 单位换算铁律**：
   - `constraints_v1.json` 中热导率 $k$ 的单位为 $\text{W/(m}\cdot\text{K)}$（如树脂 $0.20$），而几何厚度 $t_{\text{mm}}$（`mm`）与接触面积 $A_{\text{mm}^2}$（`mm²`）均为毫米基准。传导热阻必须显式换算至米制：
     $$R_{\text{cond}} = \frac{t_{\text{mm}} \times 10^{-3}}{k \cdot (A_{\text{mm}^2} \times 10^{-6})} = \frac{1000 \cdot t_{\text{mm}}}{k \cdot A_{\text{mm}^2}} \quad [\text{K/W}]$$
     （严禁直接计算 `t_mm / (k * A_mm2)` 引发 1000 倍量纲错误）。
3. **导热垫压缩率（`D03`）分母定义**：
   - 压缩率统一以导热垫**未压缩自由厚度 $t_{\text{free}}$**（`mm`，且 $t_{\text{free}} > 0$）为基准：
     $$\text{pad\_compression\_pct} = \frac{t_{\text{free}} - t_{\text{compressed}}}{t_{\text{free}}} \times 100\%$$
     有效合规区间为 `15.0% <= pad_compression_pct <= 35.0%`；若 $t_{\text{compressed}} \le 0$ 按干涉阻断。

---

## 五、 通用适用边界、陌生工程接口推断与异常码契约（v1.3 对齐评审通用性要求）

1. **适用几何与工艺边界（Scope & Non-Goals）**
   - **完全支持域（默认）**：`lceda-pro` `.eprj3` 刚性单板（`BOARD_AREA_RIGID`），板框为正交矩形或圆角矩形（支持外壳外延法兰安装耳），外部开孔位于正交六向（`north/+Y`、`south/-Y`、`east/+X`、`west/-X`、`top/+Z`、`bottom/-Z`，严格对齐 `board_features.schema.json` 的 `access_face`），上下两半壳分型 + 4 类制造工艺（`3d_print_resin`、`3d_print_nylon`、`cnc_alu`、`injection_mold`）。
   - **包络降级域（`--envelope-box`）**：含局部小缺口或非正交切角的刚性单板且无斜边侧出接口时，允许显式开启最小正交外接盒包络建模 + 板内螺丝柱定位（禁用板边卡槽模式 C）。
   - **显式拒绝域（Non-Goals，严禁硬算崩溃）**：斜边/圆弧边法向侧出接口、严重凹多边形紧贴抽壳（规避 OpenCASCADE 止口 Offset 自交异常）、柔性/软硬结合板（FPC）、多板堆叠机箱、自由曲面 ID 外观与三维 CFD 流体仿真。
2. **陌生 `.eprj3` 外部开孔自动推断与覆盖契约**
   - **几何+语义初筛**：器件同时满足 ① 封装/位号/属性命中接口或交互特征（`USB|TYPE-C|RJ45|CAN|DB9|XT30|XT60|DC|TERM|SMA|SD|TF|SW|KEY|BTN|LED` 等）且 ② `bbox_3d_mm` 距最近正交板边 `<= 3.0 mm`（或探出板边），自动归入侧向 `connectors` 并取最近板边外法向为 `access_face` / `mating_direction`；位于板内的按键/指示灯默认候选 `top` 面交互。
   - **歧义防呆与覆盖**：命中的连接器若位于板内深处（距四边均 `> 3.0 mm`，如板中调试排针）或处于转角双边等距歧义区，**默认不打穿侧壁**，写入 `extraction_warnings`（`WARN_AMBIGUOUS_CONNECTOR`），支持通过轻量 `case_override.yaml` 或 MCP/Skill 参数显式指定 `access_face` 或忽略开孔。
3. **标准异常错误码与降级告警字典（CLI / MCP / 中期异常处理证据统一口径）**
   - `ERR_INVALID_OR_MISSING_OUTLINE`：缺失闭合板框或 `format validate` 结构损坏 → 终止提取并指出缺失图元层。
   - `ERR_UNSUPPORTED_BOARD_GEOMETRY`：检测到 FPC、多板、斜边侧出接口或非正交凹多边形且未启用 `--envelope-box` → 主动拦截并给出 `--envelope-box` 降级提示。
   - `ERR_ROUTED_BOARD_UNSAFE_MOVE`：`routing_state.is_routed == true` 时请求无 Rip-up 的 Level 2 器件平移 → 强制拦截防 DRC 爆炸，提示改用 Level 1 回写或显式授权 `--allow-ripup`。
   - `ERR_PROCESS_CONSTRAINT_BLOCKER`：触发 `blocker` 级工艺红线（如 `3d_print_resin` 强制卡扣超 `A19` 许用应变、壁厚跌破 `A01/A02`、单文件多体 STL 违反 `A17`） → 阻断导出并返回替代结构建议。
   - `ERR_LCEDA_CLI_UNAVAILABLE`：`lceda-pro` 未就绪、无头会话超时或受限沙箱静默退出 → 输出 `lceda-pro doctor` 诊断指引。
   - `WARN_HEIGHT_FALLBACK_ESTIMATED` / `WARN_AMBIGUOUS_CONNECTOR`：缺失 STEP 退化至估算高度（强制保留 `C04 >= 0.80 mm` 净空并将紧耦合项标为 `undetermined`）或板内接口朝向待确认。
4. **可复用 Skill / MCP / CLI 四段式标准契约（对齐 `easyeda-*-skill`）**
   - **输入**（`.eprj3` + 工艺档位 + 变更指令/可选 `case_override.yaml`） → **EDA 操作**（`lceda-pro` 无头提取 + Level 1/2 安全回写 + `format validate` + `pcb_Drc.checkDetailed()`） → **输出**（`board_features.json`、`shell_spec.json`、`rule_check_report.json`、单件 `upper/lower_shell.stl` + `assembly_check.step`） → **验收方法**（原生 DRC `0` 错误、三维布尔干涉 `0.00 mm³`、`E09` 三方数值 100% 自洽）。

---

## 六、 v1.5 工业级几何精修、Pareto 多方案探索与精细化回写扩展契约（P9 施工基准）

> **向后兼容铁律**：以下所有 Schema 扩展均保持 `schema_version: "1.0.0"`，新增字段一律作为**可选属性（非 `required`）或带安全默认值**加入 `docs/schemas/shell_spec.schema.json`，确保既有 52 条回归测试 100% 零破坏演进。详细施工防坑指南见 `docs/05_polish_execution_plan.md`。

1. **3D 外壳工业特征几何契约（`shell_spec.json` -> `src/cad` 1:1 真实建模，禁止“有字段无几何”）**
   - **顶/底外圈边缘修饰（`enclosure.top_bottom_edge_finish`）**：可选对象 `{"style": "fillet" | "chamfer" | "none", "size_mm": number}`。`3d_print_*` 与 `injection_mold` 默认顶/底外边缘倒圆角 `R0.80 mm`；`cnc_alu` 默认顶/底外边缘做 `0.50 mm × 45°` 去毛刺倒角。分型面（`Z = parting_plane_z_mm`）外缘保持平直锐边以确保上下盖严密贴合。
   - **导热垫内顶凸台与外顶散热结构（`thermal_solution.cooling_mode` & `thermal_solution.pedestals`）**：
     - 当 `process == "cnc_alu"` 且存在有效热源时，`cooling_mode = "conduction_pedestal"`：上壳内顶必须针对每个位于 PCB 顶面（`side == "top"`）的真实热源向下延伸出 B-rep 导热凸台（`pedestals[*]`：记录 `designator`、`center_cad_mm`、`width_mm`、`length_mm`、`protrusion_height_mm`、`bottom_z_mm`、`comp_top_z_mm`、`tim_compressed_mm`），确保凸台底面与器件顶面之间精确留出压缩后导热垫厚度 $t_{\text{compressed}}$；若热源位号在顶面器件表中不存在，严禁伪造坐标生成假凸台，须跳过并记录 `WARN_PEDESTAL_TARGET_NOT_ON_TOP`。此时外顶采用不打穿内腔的盲槽散热鳍片（`fin_groove_*`）或实体导热盖，不打穿通孔。
     - 当塑料工艺开启 `thermal_coupled` 或无接触式热源时，`cooling_mode = "convection_vents"`，维持顶部通风百叶通槽。
   - **开孔引导喇叭口与插头胶壳避让沉台（`cutouts[*].overmold_recess_mm`）**：
     - 所有外部开孔必须用构造式四棱台/圆台减法在壳体外壁生成真实的 `entry_chamfer_mm × 45°` 引导倒角：倒角内起点必须以**主外壁基准面**（或沉台底面）向内 `-entry_chamfer_mm` 起算，向外单调贯通 `local_rim_thickened` 外腰线凸缘，严禁因外腰线加厚削薄普通主壁段的有效倒角深度；
     - 当 `wall_thickness + pcb_xy - protrusion > reach_depth`（或厚壁 `>= 1.6 mm` 且连接器未探出板边）时，启用 `overmold_recess_mm`（`{"enabled": true, "width_mm": ..., "height_mm": ..., "depth_mm": ..., "corner_radius_mm": 1.0, "center_on_face_cad_mm": [u, z]}`）在外壁挖出插头包胶沉台（底壁剩余厚度 `>= max(1.0 mm, min_feature_mm)`）。沉台四边必须严格夹紧在壳体安全壁面边界内（距顶/底外表面 `>= max(1.0 mm, end_finish + 0.35 mm)`、距竖直外圆角边 `>= max(1.2 mm, 0.85 * outer_fillet)`），严禁切穿顶/底外圆角边；并在 `verifier.py` `C06` 中仅当沉台完全包络开孔四边时按减薄后的有效挡墙深度校核可达性。
   - **止口局部缘口加厚（`split_lip.local_rim_thickened`）物理装配约束**：
     - 下壳内腔在 `Z <= board_thickness_mm` 区间严禁向内缩窄侵入 `inner_width_mm × inner_length_mm`（否则 PCB 无法垂直装入且触发 `C03` 干涉）。当 `local_rim_thickened == true` 时，采用分型面上下范围的 **45° 斜坡过渡外腰线微凸缘（External Rim Collar）** 配合止口中心线外移，使内外止口壁厚均真实达到 `>= min_feature_mm (0.80 mm)`，同时公止口顶端做 `lip_lead_chamfer_mm` 引导收口。
   - **45° 斜肋加强筋与无孔板边卡槽（`board_edge_slots`）**：
     - 螺丝柱加强筋采用严格 **1:1 等直角边（真实 `45.0°` 斜率）** 三角斜肋；当某方向距内侧壁 `< 2.5 mm` 且桥接走廊内无 PCB 器件 3D 包络阻挡时，自动延伸桥接至内壁（若有器件落入走廊则退回标准不桥接 45° 斜肋，防碰撞）；
     - 当 `datum_mode == "board_edge_slot"` 且无螺丝柱时，启用顶层可选对象 `board_edge_slots`（`{"enabled": bool, "ledge_width_mm": number, "lower_support_height_mm": number, "upper_clamp_height_mm": number, "clamp_z_gap_mm": number}`），生成下壳托板台阶（`Z <= 0`）与上壳避让母止口的悬臂压板台（`Z >= board_t + clamp_z_gap_mm`）。

2. **动态对流面积热模型与 Pareto 多方案探索契约（`mecheda explore` / `pareto_report.json`）**
   - `formulas.solve_thermal_network()` 保留函数签名默认参数 `effective_conv_area_mm2 = 2500.0`（兼容既有黄金单测）；`engine.solve_enclosure()` 则按外壳真实顶面+四侧面外表面积 $A_{\text{conv}} = W_{\text{out}} L_{\text{out}} + 2(W_{\text{out}} + L_{\text{out}}) H_{\text{out}} + A_{\text{fins}}$ 动态计算并写入 `thermal_solution.effective_conv_area_mm2`。
   - 新增塑料热变形温度（HDT）耦合校核：`process_profiles` 可选补充 `hdt_temp_c`（如光敏树脂 9000R `46.0 °C`）与 `relative_cost_index`，当 `T_shell_outer > min(max_touch_surface_temp_c, hdt_temp_c)` 时判 `D02 = fail`。
   - 新增 CLI 子命令 `mecheda explore [--verify-cad]` 与第 8 个 MCP 工具 `mecheda_explore_pareto`：遍历 `4 工艺 × 目标档位 × 可行定位基准`，输出 `pareto_report.json`：
     - `schema_version`: `"1.0.0"`；
     - `evaluation_stage`: 默认快速解析筛选为 `"analytical_solver_screening"`；开启 `--verify-cad`（`verify_cad=True`）时对每个求解通过的候选真机执行 B-rep 建模与 29 条规则实测（含 `_measure_min_sidewall_draft_deg` 实测拔模角、`C03` 布尔干涉、`A17` 2-流形水密、`E09` 三方自洽），标记为 `"cad_brep_verified"`；
     - `objectives_schema`: 四维最小化目标 `["outer_volume_mm3", "max_t_junction_c", "G0_selected_mm", "relative_cost_index"]`；
     - `summary`、`candidates`、`veto_log`（含 `candidate_id`、`process`、`goal`、`datum_mode`、`veto_rule_ids`、`reason`、`recommended_fix`）、`pareto_front_ids`（四维非支配解集）；
     - `recommended_candidate_id`：在 `pareto_front_ids` 内按四维 Min-Max 等权归一化得分 $\sum_{k=1}^{4} \frac{f_k - f_k^{\min}}{f_k^{\max} - f_k^{\min}}$（分母为 0 时记 0）取最小值的均衡推荐方案。

3. **Level 1 精细化几何反向回写契约（`src/eda/writeback.py`）**
   - 在保留全局主限高区 `MECHEDA_L1_ENVELOPE`（+ `RULE` + `RULE_SELECTOR`）的基础上，Level 1 回写自动追加：
     - **螺丝柱压接禁布环（`MECHEDA_BOSS_KO_<hole_id>`）**：以安装孔为中心、半径 `upper_od_mm / 2 + 0.80 mm`（对齐 `B02`）的正八边形 `REGION`（`layerId: 1`, `regionType: "PROHIBIT"`, `prohibitType: ["COMPONENT"]`；写入前若 Shapely 检测到原板顶面器件落入该环，自动降级为 `regionType: "CONSTRAINT"` 提示区，确保回写后原生 DRC 零误报）；
     - **导热凸台局部限高约束区（`MECHEDA_PED_<designator>`）**：写入凸台正下方矩形 `REGION`（`regionType: "CONSTRAINT"`），并同步绑定独立数值限高 `RULE`（`["RULE","HEIGHT","MECHEDA_PED_H_<designator>"]`，`maxHeight = bottom_z_mm - board_thickness_mm` 换算为内部 `mil`）与 `RULE_SELECTOR`（`MECHEDA_PED_SEL_<designator>`），使凸台下方具备真实独立的原生 DRC 高度门禁。
