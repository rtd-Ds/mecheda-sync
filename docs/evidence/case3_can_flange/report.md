# 工程案例闭环验收报告：案例 3：车载 CAN 节点法兰安装与接口重排（Level 2 回写）

> **案例编号**：`case3_can_flange`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`3d_print_nylon` / `flange_mount`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-14T01:25:01.569001+00:00`

面向车载 CAN 控制节点（75×50 mm，搭载 NXP TJA1050T/CM + ST L7805CD2T-TR），采用 SLS 尼龙 PA12-HP（HDT 175°C）生成带外延安装法兰（flange_mount）的抗振壳体，并在已布线板上经授权（--allow-ripup）执行 Level 2 接口重排（将南侧诊断口 J2 沿 X 轴平移 +3.0 mm 并安全拆除局部扇出线），全链路验证零干涉与备份可追溯。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.03 | 板框 75.00×50.00 mm，6 器件，4 安装孔，2 连接器 |
| 2 | `solve_baseline(3d_print_nylon/standard)` | PASS | 0.02 | 基线外廓 79.50×54.50×17.60 mm (体积 76256.4 mm³) |
| 3 | `solve(3d_print_nylon/flange_mount)` | PASS | 0.02 | 外廓 79.50×54.50×17.60 mm，C01 WC=0.825 / RSS=0.657 mm |
| 4 | `writeback(L2)` | PASS | 48.64 | status=committed，format validate error=0，无头 DRC 0 → 0，已生成 .bak 备份，迁移器件 1 个 |
| 5 | `re-sync(post-L2)` | PASS | 0.04 | 重提取重求解迁移后 PCB（J2），外壳开孔与新焊盘位置 100% 对齐 |
| 6 | `build-cad` | PASS | 2.95 | 生成 6 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 7 | `verify` | PASS | 1.59 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0000 mm，fail=0 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0000 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.825 / 0.657 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `79.50 × 54.50 × 17.60 mm` | 壁厚 `1.80 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=20 / warn=0 / fail=0 / na=9` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 2` | `committed` (`format error=0`, `DRC 0 → 0`) | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`3d_print_nylon/standard`) | 目标方案 (`3d_print_nylon/flange_mount`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `79.50 × 54.50 × 17.60` | `79.50 × 54.50 × 17.60` | — |
| 外壳外包络体积 (mm³) | `76256.4` | `76256.4` | `+0.00%` |
| 主壁厚 (mm) | `1.80` | `1.80` | `+0.00 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.90` | `+0.00 mm` |
| 最高结温 `T_j` (°C) | `104.76` (`D01=pass`) | `104.76` (`D01=pass`) | `+0.00 °C` |
| 共享壳壁温 `T_shell` (°C) | `31.63` (`D02=pass`) | `31.63` (`D02=pass`) | `+0.00 °C` |

## 四、 热耦合网络求解结果（`D01` / `D02` / `D03` / `E02`）

- 环境温度 `T_ambient`：`25.0 °C`，动态对流面积 `9049.5 mm²`
- 共享外壳壁温 `T_shell_outer`：`31.63 °C`（总功耗 `0.60 W`）
- 散热结构：被动自然对流 | `D01=pass` / `D02=pass`

| 热源位号 | 功耗 (W) | 预测结温 `T_j` (°C) | 许用上限 `T_j_max` (°C) | 温裕 (°C) | 导热垫压缩率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `U1` | `0.25` | `104.76` | `150.0` | `+45.24` | `25.0%` |
| `U2` | `0.35` | `51.54` | `125.0` | `+73.46` | `25.0%` |

## 五、 附加结构：车载/工控外延安装法兰

- 外延宽度：`10.00 mm` | 法兰长度：`16.00 mm` | 法兰厚度：`2.50 mm` | 固定孔径：`3.40 mm`

## 六、 工程制图与量化可视化（自动生成矢量 SVG）

### 外壳俯视图与 Z 向中心剖面图（Section A-A）

![外壳俯视图与Z向中心剖面图](./assets/enclosure_orthographic_section.svg)

### `C01` 公差堆叠瀑布图与多工艺 Pareto 前沿

![C01公差堆叠与多工艺Pareto前沿](./assets/tolerance_and_pareto.svg)


## 七、 多工艺候选横评与 AI 否决修正台账


- 评估深度：`analytical_solver_screening` | 候选总数：`16` | 可行解：`9` | 确定性否决：`7` | 4 维 Pareto 前沿：`9`
- 推荐均衡前沿解（4 维等权 Min-Max 归一化）：`cnc_alu__thermal_coupled`

| 候选方案 | 工艺 | 目标 | 体积 (mm³) | 壳温 / 最高结温 (°C) | 公差 G0 (mm) | 成本指数 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `3d_print_resin__standard` | `3d_print_resin` | `standard` | `78957.2` | `31.5 / 122.1` | `0.725` | `1.0` | **PARETO** |
| `3d_print_resin__compact` | `3d_print_resin` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `3d_print_resin__thermal_coupled` | `3d_print_resin` | `thermal_coupled` | `78957.2` | `31.5 / 122.1` | `0.725` | `1.0` | **PARETO** |
| `3d_print_resin__flange_mount` | `3d_print_resin` | `flange_mount` | `78957.2` | `31.5 / 122.1` | `0.725` | `1.0` | **PARETO** |
| `3d_print_nylon__standard` | `3d_print_nylon` | `standard` | `76256.4` | `31.6 / 104.8` | `0.825` | `1.8` | **PARETO** |
| `3d_print_nylon__compact` | `3d_print_nylon` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `3d_print_nylon__thermal_coupled` | `3d_print_nylon` | `thermal_coupled` | `76256.4` | `31.6 / 104.8` | `0.825` | `1.8` | **PARETO** |
| `3d_print_nylon__flange_mount` | `3d_print_nylon` | `flange_mount` | `76256.4` | `31.6 / 104.8` | `0.825` | `1.8` | **PARETO** |
| `cnc_alu__standard` | `cnc_alu` | `standard` | `72296.1` | `31.6 / 59.8` | `0.575` | `4.2` | **PARETO** |
| `cnc_alu__compact` | `cnc_alu` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `cnc_alu__thermal_coupled` | `cnc_alu` | `thermal_coupled` | `72296.1` | `31.6 / 59.8` | `0.575` | `4.2` | **PARETO** |
| `cnc_alu__flange_mount` | `cnc_alu` | `flange_mount` | `72296.1` | `31.6 / 59.8` | `0.575` | `4.2` | **PARETO** |
| `injection_mold__standard` | `injection_mold` | `standard` | `78957.2` | `31.5 / 122.1` | `0.625` | `1.5` | VETO (`A04,A05`) |
| `injection_mold__compact` | `injection_mold` | `compact` | `—` | `—` | `—` | `—` | VETO (`A01,C04,C05`) |
| `injection_mold__thermal_coupled` | `injection_mold` | `thermal_coupled` | `78957.2` | `31.5 / 122.1` | `0.625` | `1.5` | VETO (`A04,A05`) |
| `injection_mold__flange_mount` | `injection_mold` | `flange_mount` | `78957.2` | `31.5 / 122.1` | `0.625` | `1.5` | VETO (`A04,A05`) |

#### 确定性否决修正台账（Veto Log）

| 被否决方案 | 触发规则 | 否决原因 | 推荐修正路径 |
| :--- | :---: | :--- | :--- |
| `3d_print_resin__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 15.16% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `3d_print_nylon__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 17.06% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `cnc_alu__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 15.88% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `injection_mold__standard` | `A04, A05` | Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling. |
| `injection_mold__compact` | `A01, C04, C05` | Compact -20% volume target is infeasible without violating A01/C04/C05 (max achievable reduction = 19.89% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `injection_mold__thermal_coupled` | `A04, A05` | Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling. |
| `injection_mold__flange_mount` | `A04, A05` | Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling. |

## 八、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `5fae8b1ce7e18fd0...` | B-rep 体积 `31169.75 mm³` |
| `lower_shell.step` | `74d7c6cc21fee562...` | B-rep 体积 `10102.73 mm³` |
| `lower_shell.stl` | `a367f5c32df449f9...` | B-rep 体积 `10102.73 mm³`（单实体 `1`） |
| `pcb_assembly.step` | `355eba2aca407fd7...` | B-rep 体积 `7879.83 mm³` |
| `upper_shell.step` | `ad4b038873856883...` | B-rep 体积 `13187.19 mm³` |
| `upper_shell.stl` | `ff95a645030b1ac3...` | B-rep 体积 `13187.19 mm³`（单实体 `1`） |

## 九、 一键复现命令

```bash
mecheda run-case examples/case3_can_flange/case.yaml --out-dir out/case3_can_flange
```
