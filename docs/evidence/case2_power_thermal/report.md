# 工程案例闭环验收报告：案例 2：大功率驱动模块 3.5W 高热流耦合散热（跨工艺对比）

> **案例编号**：`case2_power_thermal`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`cnc_alu` / `thermal_coupled`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-14T01:24:03.908853+00:00`

面向功率驱动模块（90×65 mm，搭载 ST L7805CD2T-TR D²PAK U1=2.0W 与功率 MOSFET Q1=1.5W，总功耗 3.50W），对比光敏树脂基线（触发 9000R HDT 46°C 软化与结温超 150°C 否决），切换至 CNC 6061 铝合金壳体，由内顶导热凸台精确压紧 Laird Tflex 300 导热硅胶垫（k=1.2 W/(m·K)、25% 压缩率）配合外顶盲槽散热鳍片，联立求解动态表面积热阻网络（D01/D02/D03/E02）并完成 Level 1 螺丝柱禁布环与导热凸台局部限高回写。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.01 | 板框 90.00×65.00 mm，7 器件，4 安装孔，2 连接器 |
| 2 | `solve_baseline(3d_print_resin/standard)` | PASS | 0.01 | 基线外廓 94.90×69.90×16.50 mm (体积 109452.9 mm³) |
| 3 | `solve(cnc_alu/thermal_coupled)` | PASS | 0.01 | 外廓 93.90×68.90×15.50 mm，C01 WC=0.575 / RSS=0.475 mm |
| 4 | `build-cad` | PASS | 1.85 | 生成 4 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 5 | `verify` | PASS | 0.66 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0000 mm，fail=0 |
| 6 | `writeback(L1)` | PASS | 49.11 | status=committed，format validate error=0，无头 DRC 0 → 0，已生成 .bak 备份 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0000 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.575 / 0.475 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `93.90 × 68.90 × 15.50 mm` | 壁厚 `1.50 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=19 / warn=0 / fail=0 / na=10` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 1` | `committed` (`format error=0`, `DRC 0 → 0`) | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`3d_print_resin/standard`) | 目标方案 (`cnc_alu/thermal_coupled`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `94.90 × 69.90 × 16.50` | `93.90 × 68.90 × 15.50` | — |
| 外壳外包络体积 (mm³) | `109452.9` | `100280.5` | `-8.38%` |
| 主壁厚 (mm) | `2.00` | `1.50` | `-0.50 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.90` | `+0.00 mm` |
| 最高结温 `T_j` (°C) | `293.62` (`D01=fail`) | `106.33` (`D01=pass`) | `-187.29 °C` |
| 共享壳壁温 `T_shell` (°C) | `53.99` (`D02=fail`) | `54.03` (`D02=pass`) | `+0.04 °C` |

## 四、 热耦合网络求解结果（`D01` / `D02` / `D03` / `E02`）

- 环境温度 `T_ambient`：`25.0 °C`，动态对流面积 `12055.5 mm²`
- 共享外壳壁温 `T_shell_outer`：`54.03 °C`（总功耗 `3.50 W`）
- 散热结构：内顶导热凸台 (`2` 处) + 外顶盲槽散热鳍片 (`10` 槽) | `D01=pass` / `D02=pass`

| 热源位号 | 功耗 (W) | 预测结温 `T_j` (°C) | 许用上限 `T_j_max` (°C) | 温裕 (°C) | 导热垫压缩率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `U1` | `2.00` | `87.91` | `125.0` | `+37.09` | `25.0%` |
| `Q1` | `1.50` | `106.33` | `150.0` | `+43.67` | `25.0%` |

## 五、 工程制图与量化可视化（自动生成矢量 SVG）

### 外壳俯视图与 Z 向中心剖面图（Section A-A）

![外壳俯视图与Z向中心剖面图](./assets/enclosure_orthographic_section.svg)

### `C01` 公差堆叠瀑布图与多工艺 Pareto 前沿

![C01公差堆叠与多工艺Pareto前沿](./assets/tolerance_and_pareto.svg)


## 六、 多工艺候选横评与 AI 否决修正台账


- 评估深度：`analytical_solver_screening` | 候选总数：`12` | 可行解：`2` | 确定性否决：`10` | 4 维 Pareto 前沿：`2`
- 推荐均衡前沿解（4 维等权 Min-Max 归一化）：`cnc_alu__thermal_coupled`

| 候选方案 | 工艺 | 目标 | 体积 (mm³) | 壳温 / 最高结温 (°C) | 公差 G0 (mm) | 成本指数 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `3d_print_resin__standard` | `3d_print_resin` | `standard` | `109452.9` | `54.0 / 293.6` | `0.725` | `1.0` | VETO (`D01,D02,E02`) |
| `3d_print_resin__compact` | `3d_print_resin` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `3d_print_resin__thermal_coupled` | `3d_print_resin` | `thermal_coupled` | `109452.9` | `54.0 / 293.6` | `0.725` | `1.0` | VETO (`D01,D02,E02`) |
| `3d_print_nylon__standard` | `3d_print_nylon` | `standard` | `105740.8` | `54.5 / 241.7` | `0.825` | `1.8` | VETO (`D01,E02`) |
| `3d_print_nylon__compact` | `3d_print_nylon` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `3d_print_nylon__thermal_coupled` | `3d_print_nylon` | `thermal_coupled` | `105740.8` | `54.5 / 241.7` | `0.825` | `1.8` | VETO (`D01,E02`) |
| `cnc_alu__standard` | `cnc_alu` | `standard` | `100280.5` | `54.0 / 106.3` | `0.575` | `4.2` | **PARETO** |
| `cnc_alu__compact` | `cnc_alu` | `compact` | `—` | `—` | `—` | `—` | VETO (`A02,C04,C05`) |
| `cnc_alu__thermal_coupled` | `cnc_alu` | `thermal_coupled` | `100280.5` | `54.0 / 106.3` | `0.575` | `4.2` | **PARETO** |
| `injection_mold__standard` | `injection_mold` | `standard` | `109452.9` | `54.0 / 293.6` | `0.625` | `1.5` | VETO (`D01,E02,A04,A05`) |
| `injection_mold__compact` | `injection_mold` | `compact` | `87271.2` | `57.5 / 222.1` | `0.498` | `1.5` | VETO (`D01,E02,A04,A05`) |
| `injection_mold__thermal_coupled` | `injection_mold` | `thermal_coupled` | `109452.9` | `54.0 / 293.6` | `0.625` | `1.5` | VETO (`D01,E02,A04,A05`) |

#### 确定性否决修正台账（Veto Log）

| 被否决方案 | 触发规则 | 否决原因 | 推荐修正路径 |
| :--- | :---: | :--- | :--- |
| `3d_print_resin__standard` | `D01, D02, E02` | Junction/case temperature limit exceeded (max T_j=293.62C). Outer shell temp 53.99C exceeds material HDT 46.0C (limit 46.0C). Thermal derating margin < 15.0C. | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `3d_print_resin__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 15.52% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `3d_print_resin__thermal_coupled` | `D01, D02, E02` | Junction/case temperature limit exceeded (max T_j=293.62C). Outer shell temp 53.99C exceeds material HDT 46.0C (limit 46.0C). Thermal derating margin < 15.0C. | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `3d_print_nylon__standard` | `D01, E02` | Junction/case temperature limit exceeded (max T_j=241.66C). Thermal derating margin < 15.0C. | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `3d_print_nylon__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 17.47% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `3d_print_nylon__thermal_coupled` | `D01, E02` | Junction/case temperature limit exceeded (max T_j=241.66C). Thermal derating margin < 15.0C. | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `cnc_alu__compact` | `A02, C04, C05` | Compact -20% volume target is infeasible without violating A02/C04/C05 (max achievable reduction = 16.35% < 20.0%). | Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' or reduce tallest component height / PCB footprint. |
| `injection_mold__standard` | `D01, E02, A04, A05` | Junction/case temperature limit exceeded (max T_j=293.62C). Thermal derating margin < 15.0C. Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `injection_mold__compact` | `D01, E02, A04, A05` | Junction/case temperature limit exceeded (max T_j=222.13C). Thermal derating margin < 15.0C. Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |
| `injection_mold__thermal_coupled` | `D01, E02, A04, A05` | Junction/case temperature limit exceeded (max T_j=293.62C). Thermal derating margin < 15.0C. Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) to eliminate plastic HDT softening and reduce junction temperature. |

## 七、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `e58a50be27795b3d...` | B-rep 体积 `37888.80 mm³` |
| `lower_shell.step` | `a7519daa6cc36e4c...` | B-rep 体积 `11582.80 mm³` |
| `pcb_assembly.step` | `fffbf86f9d42ed1a...` | B-rep 体积 `11522.53 mm³` |
| `upper_shell.step` | `4a6bf6aeb958c019...` | B-rep 体积 `14783.47 mm³` |

## 八、 一键复现命令

```bash
mecheda run-case examples/case2_power_thermal/case.yaml --out-dir out/case2_power_thermal
```
