# 工程案例闭环验收报告：案例 1：最小系统极限缩体（-20% 空间压缩）

> **案例编号**：`case1_compact_mcu`  
> **总验收结论**：通过 (`passed`)  
> **工艺 / 目标**：`3d_print_resin` / `compact`（基准模式：`screw_clearance_hole`）  
> **工具版本**：`mecheda-sync 0.1.0` | 生成时间：`2026-12-12T14:14:57.882250+00:00`

基于 STM32G070 + USB-C 最小系统板（52×36 mm），采用 SLA 光敏树脂（9000R）工艺执行 compact 极限缩体，在严守 A02 最小壁厚与 C01 公差安全余量的前提下实现外包络体积缩减 >= 20%，并完成 Level 1 限高区安全回写。

## 一、 流水线执行步骤与耗时

| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |
| :--- | :--- | :---: | :---: | :--- |
| 1 | `extract` | PASS | 0.01 | 板框 52.00×36.00 mm，5 器件，4 安装孔，1 连接器 |
| 2 | `solve_baseline(standard)` | PASS | 0.01 | 基线外廓 56.90×40.90×11.20 mm (体积 26064.6 mm³) |
| 3 | `solve(3d_print_resin/compact)` | PASS | 0.00 | 外廓 55.60×39.60×8.80 mm，C01 WC=0.700 / RSS=0.545 mm |
| 4 | `build-cad` | PASS | 0.65 | 生成 6 个独立 CAD 工件（单件 STL + 装配 STEP） |
| 5 | `verify` | PASS | 0.43 | status=passed，C03=0.000000 mm³，E09 max_diff=0.0001 mm，fail=0 |
| 6 | `writeback(L1)` | PASS | 0.01 | status=committed_unverified，已生成 .bak 备份 |

## 二、 核心硬性验收指标

| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |
| :--- | :---: | :---: | :---: | :---: |
| 3D 布尔干涉体积 | `C03` | `0.000000 mm³` | `<= 1e-6 mm³` | `PASS` |
| 三方数值自洽最大偏差 | `E09` | `0.0001 mm` | `<= 0.01 mm` | `PASS` |
| 公差堆叠 Worst-Case / RSS | `C01` | `0.700 / 0.545 mm` | `G_safety >= 0.20 mm` | `PASS` |
| 外壳包络尺寸 (W×L×H) | `A02/C04` | `55.60 × 39.60 × 8.80 mm` | 壁厚 `1.50 mm` | `PASS` |
| 29 条确定性规则汇总 | `ALL` | `pass=15 / warn=0 / fail=0 / na=14` | `fail == 0` | `PASS` |
| `.eprj3` 反向回写闭环 | `Level 1` | `committed_unverified` | 备份完整 + 格式/DRC 校验 | `PASS` |

## 三、 方案对比（基线 vs 目标优化）

| 指标 | 基线方案 (`standard`) | 目标方案 (`compact`) | 变化量 |
| :--- | :---: | :---: | :---: |
| 外廓尺寸 (mm) | `56.90 × 40.90 × 11.20` | `55.60 × 39.60 × 8.80` | — |
| 外壳外包络体积 (mm³) | `26064.6` | `19375.4` | `-25.66%` |
| 主壁厚 (mm) | `2.00` | `1.50` | `-0.50 mm` |
| 顶部 Z 净距 (mm) | `0.90` | `0.50` | `-0.40 mm` |

## 五、 交付文件与 SHA-256 血缘追踪

| 产出文件 | SHA-256（前 16 位） | 说明 |
| :--- | :---: | :--- |
| `assembly_check.step` | `dc16dc13606f3ec8...` | B-rep 体积 `11328.34 mm³` |
| `lower_shell.step` | `89687820d6807182...` | B-rep 体积 `4002.60 mm³` |
| `lower_shell.stl` | `bed516cbbb551096...` | B-rep 体积 `4002.60 mm³`（单实体 `1`） |
| `pcb_assembly.step` | `e9c7cdb5d311114e...` | B-rep 体积 `2993.14 mm³` |
| `upper_shell.step` | `cd8ef8f996fd18fa...` | B-rep 体积 `4332.59 mm³` |
| `upper_shell.stl` | `f4242d53828be171...` | B-rep 体积 `4332.59 mm³`（单实体 `1`） |

## 六、 一键复现命令

```bash
mecheda run-case examples/case1_compact_mcu/case.yaml --out-dir out/case1_compact_mcu
```
