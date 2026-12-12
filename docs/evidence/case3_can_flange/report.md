# 工程案例闭环验收报告：案例 3：车载 CAN 节点法兰安装与接口重排（Level 2 回写）

> **案例编号**：`case3_can_flange`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`3d_print_nylon` / `flange_mount`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-12T14:15:05.450027+00:00`

面向车载 CAN 控制节点（75×50 mm，搭载 NXP TJA1050T/CM + ST L7805CD2T-TR），采用 SLS 尼龙 PA12-HP（HDT 175°C）生成带外延安装法兰（flange_mount）的抗振壳体，并在已布线板上经授权（--allow-ripup）执行 Level 2 接口重排（将南侧诊断口 J2 沿 X 轴平移 +3.0 mm 并安全拆除局部扇出线），全链路验证零干涉与备份可追溯。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.01 | 板框 75.00×50.00 mm，4 器件，4 安装孔，2 连接器 |
| 2 | `solve_baseline(standard)` | PASS | 0.01 | 基线外廓 79.50×54.50×17.60 mm (体积 76256.4 mm³) |
| 3 | `solve(3d_print_nylon/flange_mount)` | PASS | 0.00 | 外廓 79.50×54.50×17.60 mm，C01 WC=0.825 / RSS=0.657 mm |
| 4 | `build-cad` | PASS | 0.85 | 生成 6 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 5 | `verify` | PASS | 0.51 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0001 mm，fail=0 |
| 6 | `writeback(L2)` | PASS | 0.01 | status=committed_unverified，已生成 .bak 备份，迁移器件 1 个 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0001 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.825 / 0.657 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `79.50 × 54.50 × 17.60 mm` | 壁厚 `1.80 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=19 / warn=0 / fail=0 / na=10` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 2` | `committed_unverified` | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`standard`) | 目标方案 (`flange_mount`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `79.50 × 54.50 × 17.60` | `79.50 × 54.50 × 17.60` | — |
| 外壳外包络体积 (mm³) | `76256.4` | `76256.4` | `+0.00%` |
| 主壁厚 (mm) | `1.80` | `1.80` | `+0.00 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.90` | `+0.00 mm` |

## 四、 热耦合网络求解结果（`D01` / `D02` / `D03` / `E02`）

- 环境温度 `T_ambient`：`25.0 °C`
- 共享外壳壁温 `T_shell_outer`：`49.00 °C`（总功耗 `0.60 W`）
- 散热格栅：`未启用` | `D01=pass` / `D02=pass`

| 热源位号 | 功耗 (W) | 预测结温 `T_j` (°C) | 许用上限 `T_j_max` (°C) | 温裕 (°C) | 导热垫压缩率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `U1` | `0.25` | `122.12` | `150.0` | `+27.88` | `25.0%` |
| `U2` | `0.35` | `68.91` | `125.0` | `+56.09` | `25.0%` |

## 附加结构：车载/工控外延安装法兰

- 外延宽度：`10.00 mm` | 法兰长度：`16.00 mm` | 法兰厚度：`2.50 mm` | 固定孔径：`3.40 mm`

## 五、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `2576828d7515a0e7...` | B-rep 体积 `29750.42 mm³` |
| `lower_shell.step` | `656669b9e4254a3a...` | B-rep 体积 `10192.16 mm³` |
| `lower_shell.stl` | `110b00c6f3b80504...` | B-rep 体积 `10192.16 mm³`（单实体 `1`） |
| `pcb_assembly.step` | `ac87ae804bbcaf0a...` | B-rep 体积 `6026.33 mm³` |
| `upper_shell.step` | `bb8990919056747c...` | B-rep 体积 `13531.93 mm³` |
| `upper_shell.stl` | `e43ed56518df0616...` | B-rep 体积 `13531.93 mm³`（单实体 `1`） |

## 六、 一键复现命令

```bash
mecheda run-case examples/case3_can_flange/case.yaml --out-dir out/case3_can_flange
```
