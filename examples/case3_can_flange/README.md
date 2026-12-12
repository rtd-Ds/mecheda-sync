# 案例 3：车载 CAN 节点法兰安装与接口重排（Level 2 回写）

- **板卡**：`75.0 × 50.0 × 1.6 mm` 车载 CAN 节点板（4× M3 安装孔、`U1` `TJA1050T/CM`、`U2` `L7805CD2T-TR`、西侧 CAN 端子 `J1`、南侧 USB-C 诊断口 `J2`）
- **器件热参数出处**：NXP `TJA1050T/CM`（`T_vj = 150 °C`、`Rθ(vj-s) = 50 K/W`）+ ST `L7805CD2T-TR`（`RθJC = 3.0 °C/W`）
- **目标工艺**：`3d_print_nylon`（嘉立创 PA12-HP 尼龙，HDT `175 °C`，满足车规级耐温与耐振需求）
- **优化目标**：`flange_mount`（自动生成外延固定法兰耳 + 阶梯止口局部加厚以满足 `A17 >= 0.8 mm`）
- **双向回写**：Level 2 接口坐标重排（`J2` 沿 X 轴平移 `+3.0 mm`，带 `--allow-ripup` 局部拆线与 `.bak` 备份）

## 一键运行

```bash
mecheda run-case examples/case3_can_flange/case.yaml --out-dir out/case3_can_flange
```
