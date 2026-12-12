# `04_datasheets/` — 关键器件规格书、连接器图纸与导热垫曲线

> 本目录下所有商业 Datasheet PDF / STEP / 图片均已通过 [`.gitignore`](../../../.gitignore) 忽略，**仅本 `README.md` 受 Git 跟踪**。  
> 建议优先只摘录用到的关键页面（或按 `料号_器件名_关键页.pdf` 存放），避免塞入数千页整本手册。

## 一、 采集渠道优先级
1. **立创商城（与 BOM 料号 1:1 对齐）**：`https://item.szlcsc.com/`  
   - 直接下载元件页面的 **数据手册 PDF**（`atta.szlcsc.com/...pdf`）与 **3D 模型 STEP**（用于精确测量插头/器件实体包围盒）。
2. **原厂兜底**：TI / Infineon / onsemi / ST / ADI 官网搜索 `料号 + datasheet pdf`。
3. **连接器厂商 Drawing**：
   - Type-C（USB-IF 规范 & 对应料号规格书尺寸页）
   - XT30（AMASS 艾迈斯尺寸图，含插头外包络）
   - 车载 CAN 端子（Degson / Phoenix / Weidmuller）
4. **导热硅胶垫**：Laird Tflex / Henkel Bergquist **导热系数 vs 压缩率曲线页**（支撑 `D03` 15%–35% 压缩率与案例 2 串联热阻）。

## 二、 核对防错提醒
- ⚠️ 禁止直接把 Datasheet 中的 JEDEC `RθJA` 当作实机壳内热阻；统一记录 **`RθJC` / `RθJB`（注明页码）** 与 **`T_j_max` / `T_op_max`**。
