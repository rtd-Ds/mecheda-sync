# 案例 1：最小系统极限缩体（-20% 空间压缩）

- **板卡**：`52.0 × 36.0 × 1.6 mm` STM32G070 最小系统板（4× M2.5 安装孔、西侧 USB-C 接口 `J1`）
- **目标工艺**：`3d_print_resin`（嘉立创 9000R 光敏树脂）
- **优化目标**：`compact`（相对 `standard` 基线实现 `>= 20%` 体积压缩，同时严守 `A02`/`C01`/`C03`/`E09`）
- **双向回写**：Level 1 限高约束区（`RULE HEIGHT` + `RULE_SELECTOR`）安全回写

## 一键运行

```bash
mecheda run-case examples/case1_compact_mcu/case.yaml --out-dir out/case1_compact_mcu
```
