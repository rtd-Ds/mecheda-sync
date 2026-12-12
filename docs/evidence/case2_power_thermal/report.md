# 工程案例闭环验收报告：案例 2：大功率驱动模块功耗翻倍（2×）热耦合散热

> **案例编号**：`case2_power_thermal`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`cnc_alu` / `thermal_coupled`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-12T14:15:36.368341+00:00`

面向功率驱动模块（90×65 mm，搭载 ST L7805CD2T-TR D²PAK 与功率 MOSFET Q1），在功耗翻倍（2×）工况下切换至 CNC 6061 铝合金壳体，耦合 Laird Tflex 300 导热硅胶垫（k=1.2 W/(m·K)、25% 压缩率）与顶部散热格栅，联立求解多热源共享壁温网络（D01/D02/D03/E02）并完成 Level 1 限高区回写。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.01 | 板框 90.00×65.00 mm，4 器件，4 安装孔，2 连接器 |
| 2 | `solve_baseline(standard)` | PASS | 0.01 | 基线外廓 93.90×68.90×15.50 mm (体积 100280.8 mm³) |
| 3 | `solve(cnc_alu/thermal_coupled)` | PASS | 0.00 | 外廓 93.90×68.90×15.50 mm，C01 WC=0.575 / RSS=0.475 mm |
| 4 | `build-cad` | PASS | 0.68 | 生成 4 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 5 | `verify` | PASS | 0.40 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0001 mm，fail=0 |
| 6 | `writeback(L1)` | PASS | 0.01 | status=committed_unverified，已生成 .bak 备份 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0001 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.575 / 0.475 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `93.90 × 68.90 × 15.50 mm` | 壁厚 `1.50 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=19 / warn=0 / fail=0 / na=10` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 1` | `committed_unverified` | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`standard`) | 目标方案 (`thermal_coupled`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `93.90 × 68.90 × 15.50` | `93.90 × 68.90 × 15.50` | — |
| 外壳外包络体积 (mm³) | `100280.8` | `100280.8` | `+0.00%` |
| 主壁厚 (mm) | `1.50` | `1.50` | `+0.00 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.90` | `+0.00 mm` |

## 四、 热耦合网络求解结果（`D01` / `D02` / `D03` / `E02`）

- 环境温度 `T_ambient`：`25.0 °C`
- 共享外壳壁温 `T_shell_outer`：`53.00 °C`（总功耗 `0.70 W`）
- 散热格栅：`已启用 (4 槽)` | `D01=pass` / `D02=pass`

| 热源位号 | 功耗 (W) | 预测结温 `T_j` (°C) | 许用上限 `T_j_max` (°C) | 温裕 (°C) | 导热垫压缩率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `U1` | `0.40` | `59.78` | `125.0` | `+65.22` | `25.0%` |
| `Q1` | `0.30` | `63.46` | `150.0` | `+86.54` | `25.0%` |

## 五、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `32ad6abb56d874e4...` | B-rep 体积 `35191.37 mm³` |
| `lower_shell.step` | `719f242a59512c04...` | B-rep 体积 `11482.55 mm³` |
| `pcb_assembly.step` | `4ce91d58020dd251...` | B-rep 体积 `9391.76 mm³` |
| `upper_shell.step` | `5b2cc36b79da98c4...` | B-rep 体积 `14317.07 mm³` |

## 六、 一键复现命令

```bash
mecheda run-case examples/case2_power_thermal/case.yaml --out-dir out/case2_power_thermal
```
