# `01_eprj3_samples/` — 真实 `.eprj3` 工程与异常拦截样本

> 本目录下所有 `.eprj3` / `.eprj2` / `.eprj` / `.epcb2` / `.zip` 等工程文件均已通过 [`.gitignore`](../../../.gitignore) 忽略，**仅本 `README.md` 受 Git 跟踪**。

## 一、 建议收集的样本清单

### A. 正常主线样本（支撑 P7 三大工程案例）
1. **本机已安装/本地工程快搜**（无需联网下载）：
   ```powershell
   Get-ChildItem -Path "$env:USERPROFILE\Documents\LCEDA-Pro", "C:\Program Files", "$env:LOCALAPPDATA\Programs" -Filter *.eprj* -Recurse -ErrorAction SilentlyContinue |
     Select-Object FullName, Length
   ```
2. **开源广场推荐来源**：
   - [立创开源广场 oshwhub.com](https://oshwhub.com/)（在编辑器打开后 -> 专业版 `文件 -> 另存为本地工程` 即得 `.eprj3`）
   - [36V 大功率 DCDC 模块](https://oshwhub.com/shouchenyu/36v-high-power-low-cost-dcdc-ste)（可作工控/电源散热样本参考）
   - [spark2026 活动页](https://oshwhub.com/activities/spark2026)（高密度紧凑小板参考）
   - 官方教程 PDF：[LCEDA-Pro-Tutorial_v2.1.x.pdf](https://image.lceda.cn/files/LCEDA-Pro-Tutorial_v2.1.x.pdf)（可放至 `02_easyeda_api/`）

### B. 异常拦截样本（支撑 P7 `ERR_*` / `WARN_*` 证据集）
在开源广场搜索以下关键词，抓取后建议按 `err_<错误码>_<名称>.eprj3` 归档：
- `圆形PCB` / `异形板` / `弧边` -> 验证 `ERR_UNSUPPORTED_BOARD_GEOMETRY` 或 `--envelope-box` 降级
- `FPC柔性板` -> 验证 `ERR_UNSUPPORTED_BOARD_GEOMETRY`（`FPC_SUBSTRATE_UNSUPPORTED`）
- `拼板` / `邮票孔` -> 验证多板拦截（`board_count > 1`）与 `B09` 邮票孔/V-cut 边距
- `Type-C 小板` / `CAN 工控板` / `XT30` -> 验证板边连接器识别与 `WARN_AMBIGUOUS_CONNECTOR`
