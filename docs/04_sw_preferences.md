# SolidWorks 个人画壳结构参数偏好与 `build123d` 默认映射规范

> **文档状态**：P3 定稿（2026-12-07）  
> **对齐基线**：[`AGENTS.md`](../AGENTS.md)、[`docs/01_interfaces_and_rules.md`](./01_interfaces_and_rules.md)（v1.2）、[`docs/constraints_v1.json`](./constraints_v1.json)（v1.0.0）  
> **文档用途**：将个人在 SolidWorks 中的常规画壳工程习惯沉淀为确定性默认参数字典，作为后续 `shell_spec.json` Schema 固化、`src/cad`（`build123d`）自动建模与本机 SolidWorks STEP 干涉/剖面复核的唯一默认参数来源。

---

## 一、 设计原则与总体建模风格

1. **全链路标准单位**：所有尺寸统一采用 **`mm`、`deg`、`℃`、`K/W`、`A`**，严禁在任何配置或建模参数中混用 `mil`。
2. **单一真相源与 SW 定位**：参数化几何由开源 `build123d`（OpenCASCADE）生成并导出 `upper_shell.stl` / `lower_shell.stl`（3D 打印单件下单级）与 `assembly_check.step`；本机 SolidWorks 负责打开 `assembly_check.step` 执行第三方权威**干涉检查（目标 `0.00 mm³`）**与**剖面视图视觉评审**。
3. **居中对齐基准面（SW 友好坐标系）**：
   - `board_features.json` 内部提取仍保持统一原点规范；但在导出 `assembly_check.step` 与壳体 CAD 时，**默认将 PCB 2D 外接框中心平移至全局 `(X=0, Y=0)`**，PCB 底面位于 **`Z=0`（`pcb_bottom_face_z0`）**。
   - 效果：在 SolidWorks 中打开 STEP 后，**前视基准面（Front）**与**右视基准面（Right）**天然平分壳体与板卡对称中心，**上视基准面（Top）**天然贴合 PCB 底面，无需手动新建辅助基准面即可直接拉剖面与做配合/干涉检查。
4. **紧固优先级**：光敏树脂（`3d_print_resin`）脆性大，**默认禁用卡扣、统一采用螺丝柱紧固**（对齐 `A19`）；仅在 SLS 尼龙（`3d_print_nylon`）或注塑（`injection_mold`）且用户显式指定无螺钉外观时才允许启用辅助卡扣。

---

## 二、 主壁厚与外轮廓圆角偏好（按工艺自动切换）

个人在 SolidWorks 画壳时**按制造工艺自动切换推荐主壁厚 `t_wall`**，外轮廓竖直棱边与顶/底边缘优先倒圆角（兼顾握持手感与 3D 打印去应力）：

| 工艺代码（`process`） | 默认主壁厚 `t_wall` (`mm`) | 规则下限 `A01/A02` (`mm`) | 极限缩体可退让壁厚 (`mm`) | 外壳竖边圆角 `R_edge` (`mm`) | 顶/底面外棱倒角/圆角 (`mm`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`3d_print_resin`**（默认样机） | **2.0** | 1.5 | 1.6（不建议贴死 1.5） | **2.5**（范围 2.0–3.0） | 0.8–1.0（圆角或 0.5×45° 倒角） |
| **`3d_print_nylon`**（SLS PA12） | **1.8** | 1.2 | 1.5 | **2.0**（范围 2.0–3.0） | 0.8 |
| **`cnc_alu`**（6061 铝合金） | **1.5** | 1.0 | 1.2 | **2.0**（内腔垂直角 `>= 1.0`，对齐 `A18`） | 0.5×45° 倒角（CNC 去毛刺） |
| **`injection_mold`**（ABS/PC） | **2.0** | 1.2（上限 3.5） | 1.5 | **2.5**（含外表面 `>= 1.0°` 拔模） | 1.0（顶底边圆角） |

> **说明**：在“案例 1：极限缩体（-20%）”中，求解器可按 Pareto 策略将主壁厚从默认推荐值向 `极限缩体可退让壁厚` 收敛，但严禁突破 `constraints_v1.json` 的 `A01/A02` 最低门禁。

---

## 三、 上下盖分型面与阶梯内止口偏好（Lip & Groove）

### 3.1 分型面高度策略（`parting_plane_z`）
- **优先规则**：沿 **PCB 顶面（`z = board.thickness_mm`）** 或 **主外部连接器中心线附近** 分型，使下壳形成稳固的定位底座、上盖罩住高器件。
- **开孔跨缝规避**：当侧向接口（如 USB-C、端子座）高度较小且靠近板面时，优先让下壳包住 PCB 边缘并留出完整上开口（由上壳顶缘压接封口），或让上壳做“U 型挂壁包覆”，减少连接器正中对半劈缝带来的错台风险。

### 3.2 阶梯内止口几何参数（对齐 `C02` 与 `A17`）
```text
        外侧（上壳或下壳外裙边）
       ┌─────────┐
       │ t_outer │
       │   ┌─────┘  ← 轴向顶面预留间隙 z_tip_gap = 0.25~0.30 mm（防止口顶死）
       │   │  ▲ c_lip（单边装配间隙，随工艺切换）
       │   │  ▼
   ┌───┘   └─────────┐
   │  t_inner        │  ← 止口配合高度 h_lip = 1.2 mm（范围 1.0~1.5 mm）
   │                 │
   └─────────────────┘
```

- **默认配合方向**：**下壳做内凸缘（公止口）、上壳做外凹槽（母止口）**（也可配置反转；下凸上凹在装入 PCB 后更易对准扣合且防尘防滴水）。
- **默认核心尺寸**：
  - 止口搭接高度 `lip_height_mm`：**`1.2 mm`**（允许范围 `1.0 – 1.5 mm`）；
  - 止口单边配合间隙 `lip_clearance_mm`（严格遵循 `constraints_v1.json` `C02`）：
    - `3d_print_resin`：**`0.20 mm`**
    - `3d_print_nylon`：**`0.25 mm`**
    - `cnc_alu`：**`0.10 mm`**
    - `injection_mold`：**`0.15 mm`**
  - 止口根部厚度分配与 **`A17` 最小特征门禁保护**：
    - 常规等壁厚壳体优先取 `t_outer ≈ 0.5 * t_wall`、`t_inner = t_wall - t_outer - lip_clearance_mm`；
    - **工程校验修正**：当 `t_wall = 2.0 mm`（树脂）时，`1.0 - 0.20 = 0.80 mm`，恰好满足 `A17` 最小特征 `0.80 mm`；但当 `3d_print_nylon`（`t_wall = 1.8 mm`, `c_lip = 0.25 mm`）或 `cnc_alu`（`t_wall = 1.5 mm`）按等壁厚对半切分时，内侧止口厚度会跌破 `0.80 mm` 触发 `A17` 报错！
    - **自动补偿策略（SolidWorks 习惯）**：若计算得 `min(t_outer, t_inner) < min_feature_mm (0.80 mm)`，`build123d` 自动在分型口上下 `3.0 mm` 高度范围内将壳体内壁**局部向内加厚至 `t_rim >= 2 * min_feature_mm + lip_clearance_mm`**（如尼龙局部加厚至 `2.0 mm`，实现 `0.85 + 0.25 + 0.90 = 2.0 mm`），加厚过渡带采用 `45°` 倒角衔接，既保证 `A17` 零报错，又不增加整壳外尺寸。
  - 止口端部轴向避让间隙 `lip_axial_clearance_mm`：**`0.25 mm`**（确保上下壳靠外圈主平面压紧定位，绝不出现止口顶死导致壳缝张开）；
  - 内止口前端装配引导倒角 `lip_lead_chamfer_mm`：**`0.3 mm × 45°`**。

---

## 四、 螺丝柱、螺钉规格与加强筋偏好（对齐 `A08`、`A10`、`B02`）

### 4.1 紧固形式默认值
- **塑料/3D 打印工艺默认方案**：**自攻螺丝紧固** —— 下壳开沉头通孔，自下而上穿过下壳通孔柱与 PCB 安装孔，最终攻入上壳顶部下垂的光孔螺丝柱。
- **PCB 夹持方式**：**上下柱夹持（Clamping）** —— 下壳立柱端面托住 PCB 底面（含板边环形支撑台），上壳螺丝柱端面压紧 PCB 顶面（端面与 PCB 顶面理论零间隙或 `-0.05 mm` 压紧余量，在 PCB 孔周留出器件禁布区）。
- **CNC 铝合金切换**：自动将上壳“自攻光孔”切换为**机丝攻丝底孔**（取消塑料自攻余量）。

### 4.2 常用螺钉规格与螺丝柱几何参数表（全量满足 `A10` & `B02`）

| 螺钉规格 | 适用场景 / 自动匹配孔径区间 | PCB 孔径 `pcb_hole_mm` | 单边螺钉旷量 `delta_float` (`mm`) | 下壳通孔 `lower_id` (`mm`) | 下壳沉头孔 `cbore_dia` (`mm`) | 上壳自攻光孔 `boss_id` (`mm`) | 上壳柱外径 `boss_od` (`mm`) | 下壳支撑柱外径 (`mm`) | `A10` 柱壁厚 / 径比自检（vs 树脂限值 `>=1.2mm`, `>=1.8`） | `B02` 推荐最小净距半径 (`mm`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **M2** | 极限缩体 `-20%` / 紧凑小板（`hole <= 2.4`） | **2.20** | 0.100 | 2.20 | 4.20 | 1.75 *(CNC: 1.60)* | **4.20** | **4.60** | 上 `(4.2-1.75)/2 = 1.225 mm` / `2.40`；下 `1.20 mm` | `2.30 + 0.80 = 3.10` |
| **M2.5** | **常规嵌入式默认**（`2.4 < hole <= 2.9`） | **2.70** | 0.100 | 2.75 | 5.20 | 2.15 *(CNC: 2.05)* | **5.00** | **5.40** | 上 `(5.0-2.15)/2 = 1.425 mm` / `2.33`；下 `1.325 mm` | `2.70 + 0.80 = 3.50` |
| **M3** | **大板/动力/车载默认**（`hole > 2.9`） | **3.25** | 0.125 | 3.25 | 6.20 | 2.60 *(CNC: 2.50)* | **6.00** | **6.20** | 上 `(6.0-2.60)/2 = 1.700 mm` / `2.31`；下 `1.475 mm` | `3.10 + 0.80 = 3.90` |

> **关键细节**：
> 1. 下壳沉头底面剩余承压厚度 `cbore_floor_thickness_mm >= 1.2 mm`（若底壁仅 `1.5–2.0 mm` 不足做深沉头，则自动向下/向上做局部沉头凸台或减浅沉头并配合盘头螺钉）。
> 2. 上壳自攻光孔深度 `boss_hole_depth_mm`：至少覆盖螺钉有效咬合长度 `>= 2.5 × d_nominal`（如 M2.5 至少 `6.5 mm`，M3 至少 `7.5 mm`），且孔底距外壳顶面留足 **`>= 1.2 mm`（不低于 `0.6 × t_wall`）** 防止穿顶或外表面缩痕（注塑）。

### 4.3 螺丝柱防断加强筋规范（对齐 `A08` & 3D 打印防断偏好）
- **根部加强筋（默认必加）**：所有悬垂高度 `> 3.0 mm` 的上下壳螺丝柱，根部默认生成 **4 条十字正交三角形加强筋**（或连接至最近侧壁的延伸筋）：
  - 筋厚 `t_rib`：3D 打印 / CNC 取 **`1.0 mm`**；注塑取 **`0.6 × t_wall`**（默认 `1.2 mm`，落入 `0.5–0.7 × t_wall`）；
  - 筋高：沿柱身覆盖 **`50%–70%`** 柱高，与柱底平面呈 `45°` 坡角或斜肋；
  - 柱根倒圆角 `boss_root_fillet_mm`：**`0.5 mm`**（降低打印/受力根部应力集中）；
  - **紧靠侧壁的螺丝柱**：若螺丝柱外圆距壳体内壁 `< 2.5 mm`，直接与侧壁做**筋条桥接融合**（防止形成窄缝积渣或无法清支撑的死角）。

---

## 五、 PCB 定位基准与 X / Y / Z 装配间隙默认值（对齐 `C01`、`C04`、`C05`）

| 几何间隙参数 | 默认模式（`standard`） | 极限缩体模式（`compact`，如案例 1） | 对应约束规则 | 备注 |
| :--- | :---: | :---: | :---: | :--- |
| **默认定位基准模式** | `screw_clearance_hole`（模式 A） | `screw_clearance_hole` 或无孔时切换 `board_edge_slot`（模式 C） | `C01` | 上下螺丝柱夹持 PCB 定位；若板无安装孔则退化为内腔卡槽 |
| **PCB 板边到壳体内壁 XY 间隙** | **`0.45 mm`**（范围 `0.40–0.50`） | **`0.30 mm`** | `C05` | 螺丝/销钉基准要求 `>= 0.30 mm`；卡槽模式取 `0.20 mm`（`0.15–0.30`） |
| **顶面最高器件到上壳内顶 Z 间隙** | **`0.90 mm`**（范围 `0.80–1.00`） | **`0.50 mm`** | `C04` | 当存在 `height_source == "estimated"` 时强制告警并保留 `>= 0.80 mm` |
| **底面最高器件到下壳内底 Z 间隙** | **`0.90 mm`**（无底面器件时下壳立柱净空取 **`1.50 mm`**） | **`0.50 mm`**（无底面器件取 `1.00 mm`） | `C04` | 无底面器件时下支撑柱仍建议留 `1.0–1.5 mm` 方便焊盘/焊脚余量 |
| **焊盘/过孔通孔焊脚底部预留** | **`1.20 mm`**（当检测到 `mounting_type == "tht"` 插件引脚时） | **`0.80 mm`** | `C03` / `C04` | 防止直插元件剪脚后顶穿下壳底面 |

---

## 六、 外部连接器开孔与局部沉台偏好（对齐 `C01`、`C06`）

1. **开孔轮廓公差计算口径（`C01` 双口径输出）**：
   - `standard` 默认方案采用 **Worst-Case（零干涉硬承诺）** 计算开孔半宽/半高增量 $G_0$：
     $$G_{0,\text{wc}} = G_{\text{safety}} (0.20) + \Delta_{\text{float}} + \Delta_{\text{cutout}}(\text{process}) + \Delta_{\text{smt}}(0.10) + \Delta_{\text{conn}}(0.10)$$
     （例：M2.5 + 嘉立创光敏树脂默认单边增量 $G_{0,\text{wc}} = 0.20 + 0.10 + 0.20 + 0.10 + 0.10 = \mathbf{0.70\text{ mm}}$）。
   - `compact` 极限缩体方案同时输出 **RSS（统计紧凑）** 参考值：
     $$G_{0,\text{rss}} = 0.20 + \Delta_{\text{float}} + \sqrt{\Delta_{\text{cutout}}^2 + 0.10^2 + 0.10^2}$$
     （例：M2.5 + 树脂 $G_{0,\text{rss}} = 0.20 + 0.10 + \sqrt{0.20^2 + 0.10^2 + 0.10^2} \approx \mathbf{0.545\text{ mm}}$）。
2. **外侧引导倒角**：所有外部连接器、拨码开关、复位按键开孔外沿默认施加 **`0.40 mm × 45°`** 引导倒角（满足 `C06 >= 0.30 mm`）。
3. **插头外包络减薄沉台（Overmold Pocket）**：
   - 当连接器前端未探出壳体外壁，且外壳壁厚与间隙之和导致插头可达深度受限（`wall_outer_face_to_receptacle_mm > plug_reach_depth_mm` 或 `> 1.5 mm`）时，在壳体外侧沿接口中心自动挖出**矩形圆角沉台**：
     - 沉台轮廓：在 `plug_overmold_clearance_mm`（若缺失则按接口开孔外扩 `2.0 mm`）基础上形成口袋；
     - 沉台四角圆角：`R1.0 mm`（CNC 工艺满足 `A18`）；
     - 沉台底壁保留厚度：确保局部剩余壁厚 `>= max(1.0 mm, min_feature_mm)`，或直接将该孔阶梯外扩至完整通孔避让。

---

## 七、 与后续模块（`shell_spec.json` & `src/cad`）的默认值映射摘要

以下键值将在 P5 冻结 `shell_spec.schema.json` 时作为默认预设直接加载：

```json
{
  "preference_profile": "sw_personal_v1",
  "cad_origin_policy": {
    "xy_origin": "pcb_bbox_center",
    "z_origin": "pcb_bottom_face_z0"
  },
  "default_process": "3d_print_resin",
  "wall_thickness_by_process_mm": {
    "3d_print_resin": 2.0,
    "3d_print_nylon": 1.8,
    "cnc_alu": 1.5,
    "injection_mold": 2.0
  },
  "outer_fillet_radius_mm": 2.5,
  "split_lip": {
    "style": "stepped_inner_lip",
    "lower_male_upper_female": true,
    "lip_height_mm": 1.2,
    "lip_axial_tip_gap_mm": 0.25,
    "lip_lead_chamfer_mm": 0.3,
    "auto_local_rim_thicken_for_a17": true
  },
  "fastening": {
    "policy": "self_tapping_screw_boss",
    "snap_fit_allowed_processes": ["3d_print_nylon", "injection_mold"],
    "auto_screw_by_pcb_hole_mm": [
      { "max_hole_mm": 2.4, "spec": "M2" },
      { "max_hole_mm": 2.9, "spec": "M2.5" },
      { "max_hole_mm": 99.0, "spec": "M3" }
    ],
    "boss_ribs_count": 4,
    "boss_rib_thickness_mm": 1.0,
    "boss_root_fillet_mm": 0.5
  },
  "clearances_mm": {
    "standard": { "pcb_xy": 0.45, "comp_z": 0.90, "tht_bottom_z": 1.20 },
    "compact": { "pcb_xy": 0.30, "comp_z": 0.50, "tht_bottom_z": 0.80 }
  },
  "connector_cutouts": {
    "default_stackup_mode": "worst_case",
    "entry_chamfer_mm": 0.40,
    "enable_overmold_recess_pocket": true,
    "recess_pocket_corner_radius_mm": 1.0
  }
}
```
