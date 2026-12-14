# 工程案例闭环验收报告：案例 1：最小系统极限缩体（-20% 空间压缩）

> **案例编号**：`case1_compact_mcu`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`3d_print_resin` / `compact`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-14T01:23:10.435618+00:00`

基于 STM32G070 + USB-C 最小系统板（52×36 mm），采用 SLA 光敏树脂（9000R）工艺执行 compact 极限缩体，在严守 A02 最小壁厚与 C01 公差安全余量的前提下实现外包络体积缩减 >= 20%，并完成 Level 1 限高区安全回写。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.01 | 板框 52.00×36.00 mm，7 器件，4 安装孔，1 连接器 |
| 2 | `solve_baseline(3d_print_resin/standard)` | PASS | 0.01 | 基线外廓 56.90×40.90×11.20 mm (体积 26064.8 mm³) |
| 3 | `solve(3d_print_resin/compact)` | PASS | 0.00 | 外廓 55.60×39.60×8.80 mm，C01 WC=0.700 / RSS=0.545 mm |
| 4 | `build-cad` | PASS | 1.43 | 生成 6 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 5 | `verify` | PASS | 0.65 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0000 mm，fail=0 |
| 6 | `writeback(L1)` | PASS | 52.26 | status=committed，format validate error=0，无头 DRC 0 → 0，已生成 .bak 备份 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0000 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.700 / 0.545 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `55.60 × 39.60 × 8.80 mm` | 壁厚 `1.50 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=15 / warn=0 / fail=0 / na=14` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 1` | `committed` (`format error=0`, `DRC 0 → 0`) | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`3d_print_resin/standard`) | 目标方案 (`3d_print_resin/compact`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `56.90 × 40.90 × 11.20` | `55.60 × 39.60 × 8.80` | — |
| 外壳外包络体积 (mm³) | `26064.8` | `19375.5` | `-25.66%` |
| 主壁厚 (mm) | `2.00` | `1.50` | `-0.50 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.50` | `-0.40 mm` |

## 四、 工程制图与量化可视化（自动生成矢量 SVG）

### 外壳俯视图与 Z 向中心剖面图（Section A-A）

![外壳俯视图与Z向中心剖面图](./assets/enclosure_orthographic_section.svg)

### `C01` 公差堆叠瀑布图与多工艺 Pareto 前沿

![C01公差堆叠与多工艺Pareto前沿](./assets/tolerance_and_pareto.svg)


## 五、 多工艺候选横评与 AI 否决修正台账


- 评估深度：`analytical_solver_screening` | 候选总数：`8` | 可行解：`6` | 确定性否决：`2` | 4 维 Pareto 前沿：`3`
- 推荐均衡前沿解（4 维等权 Min-Max 归一化）：`cnc_alu__compact`

| 候选方案 | 工艺 | 目标 | 体积 (mm³) | 壳温 / 最高结温 (°C) | 公差 G0 (mm) | 成本指数 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `3d_print_resin__standard` | `3d_print_resin` | `standard` | `26064.8` | `25.0 / 25.0` | `0.700` | `1.0` | FEASIBLE |
| `3d_print_resin__compact` | `3d_print_resin` | `compact` | `19375.5` | `25.0 / 25.0` | `0.545` | `1.0` | **PARETO** |
| `3d_print_nylon__standard` | `3d_print_nylon` | `standard` | `24713.1` | `25.0 / 25.0` | `0.800` | `1.8` | FEASIBLE |
| `3d_print_nylon__compact` | `3d_print_nylon` | `compact` | `17589.0` | `25.0 / 25.0` | `0.632` | `1.8` | **PARETO** |
| `cnc_alu__standard` | `cnc_alu` | `standard` | `22750.2` | `25.0 / 25.0` | `0.550` | `4.2` | FEASIBLE |
| `cnc_alu__compact` | `cnc_alu` | `compact` | `16439.0` | `25.0 / 25.0` | `0.450` | `4.2` | **PARETO** |
| `injection_mold__standard` | `injection_mold` | `standard` | `26064.8` | `25.0 / 25.0` | `0.600` | `1.5` | VETO (`A04,A05`) |
| `injection_mold__compact` | `injection_mold` | `compact` | `20476.4` | `25.0 / 25.0` | `0.473` | `1.5` | VETO (`A04,A05`) |

#### 确定性否决修正台账（Veto Log）

| 被否决方案 | 触发规则 | 否决原因 | 推荐修正路径 |
| :--- | :---: | :--- | :--- |
| `injection_mold__standard` | `A04, A05` | Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling. |
| `injection_mold__compact` | `A04, A05` | Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls (injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft). | Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling. |

## 六、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `b07b26e269d9bbe4...` | B-rep 体积 `11945.98 mm³` |
| `lower_shell.step` | `c22fd29fe907de7a...` | B-rep 体积 `4111.18 mm³` |
| `lower_shell.stl` | `a8c46f028f8bcf87...` | B-rep 体积 `4111.18 mm³`（单实体 `1`） |
| `pcb_assembly.step` | `af21219e150fbb23...` | B-rep 体积 `3390.08 mm³` |
| `upper_shell.step` | `77c5026dbc591300...` | B-rep 体积 `4444.72 mm³` |
| `upper_shell.stl` | `74be70508cb421ee...` | B-rep 体积 `4444.72 mm³`（单实体 `1`） |

## 七、 一键复现命令

```bash
mecheda run-case examples/case1_compact_mcu/case.yaml --out-dir out/case1_compact_mcu
```
