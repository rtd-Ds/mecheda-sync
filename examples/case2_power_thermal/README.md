# 案例 2：大功率驱动模块功耗翻倍（2×）热耦合散热

- **板卡**：`90.0 × 65.0 × 1.6 mm` 功率驱动板（4× M3 安装孔、`U1` `L7805CD2T-TR` D²PAK、`Q1` 功率管、西侧 XT30 电源 `J1`、东侧电机端子 `J2`）
- **器件热参数出处**：`C15077` ST `DS0422 Rev 36`（`RθJC = 3.0 °C/W`、`T_OP = 125 °C`）+ Laird `Tflex 300`（`k = 1.2 W/(m·K)`）
- **目标工艺**：`cnc_alu`（6061 铝合金，`k = 167 W/(m·K)`，克服光敏树脂 9000R 低 HDT 46°C 与低导热瓶颈）
- **优化目标**：`thermal_coupled`（联立求解多热源共享壳温网络、25% 导热垫压缩率与散热格栅）

## 一键运行

```bash
mecheda run-case examples/case2_power_thermal/case.yaml --out-dir out/case2_power_thermal
```
