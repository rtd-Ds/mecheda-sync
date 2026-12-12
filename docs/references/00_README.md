# MechEDA-Sync 外部参考资料与官方参数事实核对索引（`00_README.md`）

> **建立日期**：2026-12-08  
> **用途**：集中管理本项目的真实工程样本、嘉立创 EDA 官方 API/CLI/格式资料、嘉立创加工工艺规范（PCB/FPC/3DP/CNC）、器件 Datasheet 以及大赛规则证据。  
> **Git 仓库隔离说明**：所有第三方 PDF、Datasheet、`.eprj3`/`.eprj2` 工程样本、下载的网页 HTML/截图及 `02_easyeda_api/` 下克隆的外部仓库均已加入 [`.gitignore`](../../.gitignore)，**仅本索引、各子目录说明与抓取脚本受 Git 跟踪**，严防大文件与第三方版权资料误推公开仓库。

---

## 一、 事实核对与防幻觉铁律

1. **API 符号名核验第一铁律**：任何在代码或文档中引用的嘉立创 EDA 专业版扩展 API 符号，**必须**在官方 [`pro-api.html`](https://prodocs.lceda.cn/cn/api/reference/pro-api.html) 左栏或本地执行 `lceda-pro doc api` / `lceda-pro doc class <Name>` 实测确认存在；搜不到的符号一律视为幻觉（参见 [docs/03_eprj3_probe_notes.md](../03_eprj3_probe_notes.md) 中对 `model3DBBox` 的实测勘误）。
2. **工艺文档时效纪律**：嘉立创工艺能力与材料物性页会随产线升级改版，保存 PDF/HTML 时**文件名必须带抓取日期**（如 `jlc_3dp_9000r_2026-12-08.pdf`），并在下表标注**来源 URL + 抓取日期 + 页码/表名**。
3. **热阻 `RθJA` 幻觉隔离**：器件 Datasheet 中的 `RθJA` 基于 JEDEC 标准测试板测得，**不得直接等价于本项目实际 PCBA 的热阻**。热阻网络（`D01`/`D02`/`E02`）中优先使用 Datasheet 的 `RθJC` / `RθJB`（注明页码），`RθJA` 仅作量级参考与无外壳自由对流基准对比。
4. **私有未公开字段处理**：官方仓库与公开文档不保证覆盖 `.epcb2` 私有内部字段或无头 CLI 在特定边界下的行为，该部分以本机 `lceda-pro` 实机 Probe 结果为准（已记录于 [docs/03_eprj3_probe_notes.md](../03_eprj3_probe_notes.md)）。

---

## 二、 目录结构说明

```text
docs/references/
├── 00_README.md          # 本文件：资料清单 + 参数出处与事实核对总表（Git 跟踪）
├── collect_refs.ps1      # 一键克隆官方 Skill 仓库与拉取可直连文档脚本（Git 跟踪）
├── 01_eprj3_samples/     # 真实 .eprj3/.eprj2 工程 + 异常样本（圆形/异形/FPC/拼板）（已忽略）
├── 02_easyeda_api/       # 官方 easyeda-*-skill 仓库克隆 + prodocs PDF/MD（已忽略）
├── 03_jlc_process/       # PCB / FPC / 3DP / CNC 工艺与材料参数 PDF（文件名带日期，已忽略）
├── 04_datasheets/        # 关键器件/连接器/导热垫 Datasheet 与 3D STEP 摘录（已忽略）
└── 05_competition/       # 赛事活动页 HTML + 截图 + FAQ（已忽略）
```

---

## 三、 参数出处与事实核对总表（Fact-Check Ledger）

> **状态枚举**：`待核对` | `一致` | `存在偏差(待同步)` | `已实测` | `工程经验默认(无官方唯一值)`  
> 收集到第一批资料丢入对应子目录后，将统一逐行核对并回写本表，再同步更新 [`docs/constraints_v1.json`](../constraints_v1.json)、[`docs/04_sw_preferences.md`](../04_sw_preferences.md) 与 `src/`。

### 3.1 嘉立创 EDA API / CLI / `.eprj3` 实测字段与能力

| 条目 / 符号 | 当前项目口径 | 来源文件 / URL | 核对状态 | 实测版本 / 日期 / 备注 |
| :--- | :--- | :--- | :--- | :--- |
| `model3DBBox` 字段 | **不存在**（已改用 `step_bbox` + `otherProps` 分级提取） | `docs/03_eprj3_probe_notes.md` / `local_api_index_2026-12-08.txt` | `已实测` | `lceda-pro 4.1.126` 实机与 `.epcb2` 源码验证 |
| `PCB_Drc.checkDetailed()` | 存在，返回 `violations` 与 `groups`（注意 `doc api --class-name` 须传大写 `PCB_Drc`；`PCB_Dfm` 亦可用） | `02_easyeda_api/local_doc_search_drc_2026-12-08.txt` / `extension-dev-skill/recipes/pcb_drc_check.md` | `已实测` | 2026-12-08 CLI `doc api --search drc` 验证 |
| `PCB_ManufactureData.get3DFile()` | 存在，支持导出含元件模型的 STEP | `02_easyeda_api/extension-dev-skill/recipes/pcb_manufacture_data.md` | `已实测` | P1 在 `BLDC_Controller` 导出 `39.5 MB` STEP 成功 |
| `lceda-pro` CLI 无头模式 | `open --headless` / `invoke` / `format validate` / `doc api|external|format` / `--mcp` | `02_easyeda_api/installed_docs/{cli-for-ai,easyeda-cli}.md` & `local_cli_help_2026-12-08.txt` | `已实测` | 2026-12-08 从客户端安装目录核对确认；PowerShell 捕获需 UTF-8 输出编码 + `| Out-String` |
| `.epcb2` 坐标、`["R",...]` 路径与 `REGION` | 实际记录头为 `DOCHEAD`；PCB 图元为 `mil`；`["R", x, y, w, h, rot, r]` 锚点 `(x,y)` 为左上角；`REGION.prohibitType` 兼有数字码与字符串枚举；SMD 焊盘可能带零尺寸 `hole` | `02_easyeda_api/easyeda-eprj3-skill/docs/format-reference.md` / `easyeda-eprj3-format/example/eprj3-example` / `installed_docs/easyeda-format.md` | `已实测(已同步代码)` | **2026-12-08 发现并同步**：已为 `src/eda/epcb2_parser.py` 补齐 `["R",...]`、`CARC` 与字符串 `prohibitType` 解析并新增回归测试 |

### 3.2 嘉立创制造工艺与材料参数（对应 `docs/constraints_v1.json`）

| 规则ID / 参数路径 | 当前值 | 单位 | 预期官方出处（`03_jlc_process/`） | 核对状态 | 实际文件 / 页码表名 / 抓取日期 | 核对结论与同步动作 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `3d_print_resin` 最小壁厚 (`A02`) | `1.5`（推荐 `2.0`） | `mm` | `jlc3dp_design_guideline_2026-12-08.html` / `jlc3dp_cn_must_read_40026_2026-12-08.html` | `一致` | Sec 2 (`100x100mm -> 1.5mm`, snaps/fasteners `>1.5mm`), 40026 第三条 (`>1.2mm`, 局部 `>=0.8mm`), 2026-12-08 (页更新 Nov 04, 2026) | `1.5 mm` 与官方结构件/100mm 级标准完全一致 |
| `3d_print_resin` 最小特征 (`A17`) | `0.8` | `mm` | `jlc3dp_design_guideline_2026-12-08.html` / `40026` / `9000R` | `一致` | Sec 3 Min Embossed/Engraved `0.8x0.8mm`, 40026 第三条局部薄壁 `>=0.8mm`, 9000R 壁厚 `0.8mm`, 2026-12-08 | 与官方口径一致 |
| `3d_print_resin` 悬垂角 (`A17`) | `45.0` | `deg` | `jlc3dp_design_guideline_2026-12-08.html` | `工程经验默认(无官方唯一值)` | — | SLA 常见无支撑自承悬垂角工程保守默认值，官方页面未单独规定角度阈值 |
| `3d_print_resin` 9000R 物性（`eps_allow` / `k` / HDT） | `eps_allow: 0.8–1.2%`、`k: 0.20` | `%` / `W/(m·K)` | `jlc3dp_9000r_resin_2026-12-08.html` / `jlc3dp_cn_ledo6060_60391_2026-12-08.html` | `一致(附工程折减说明)` | 9000R 表 (Oct 27, 2025): HDT `46℃(44~57℃)`, 断裂伸长率 `8-14%`; LEDO 6060: HDT `56℃`, 断裂伸长率 `10-11%`, 2026-12-08 | `0.8-1.2%` 为卡扣弹性许用应变（远低于 8-14% 断裂伸长率）；同时注意 9000R HDT 仅 `46℃` |
| `3d_print_resin` 公差 & 运动间隙 (`cutout_pos_tol` / `linear_tol` / `mating` / `moving`) | `0.20` / `0.3%` / `0.20` / `0.50` | `mm` / `%` | `jlc3dp_9000r_resin_2026-12-08.html` / `jlc3dp_design_guideline_2026-12-08.html` / `40026` | `一致(已同步修正)` | Sec 5A 配合 `0.2mm`, Sec 5B 运动 `0.5mm`, Sec 10A/40026 第十四条 `±0.2mm (<=100mm), ±0.3% (>100mm)`, 2026-12-08 | **已修正两处偏差**：`linear_tol_pct_over_100mm` `0.2->0.3`，`moving_part_clearance_min_mm` `0.30->0.50` |
| `3d_print_resin` 单件 STL 下单规范 (`A17`) | 每文件 1 个独立闭合网格 (`upper/lower_shell.stl`) | `count` | `jlc3dp_cn_must_read_40026_2026-12-08.html` | `一致` | 40026 第四条（2026-05-18 更新）原文：“禁止一个文件内放多个模型或成套装配图”, 2026-12-08 | 官方原文 1:1 佐证 |
| `3d_print_nylon` PA12-HP 壁厚 / 特征 / 公差 / 间隙 (`A02`/`A17`/`C02`) | `1.2`（推 `1.8`）/ `0.8` / `0.30` / `0.4%` / `0.25` / `0.60` | `mm` / `%` | `jlc3dp_pa12_hp_nylon_2026-12-08.html` / `jlc3dp_design_guideline_2026-12-08.html` / `40026` | `一致(已同步修正)` | PA12-HP (Jul 30, 2026): MJF, 壁厚 `1mm`, HDT `175℃`, 断裂伸长率 `20%`, 公差 `±0.3mm / ±0.4%`; Guideline Sec 5A `0.2-0.4mm`, Sec 5B `0.6mm`, 2026-12-08 | **已修正两处偏差**：`linear_tol_pct_over_100mm` `0.3->0.4`，`moving_part_clearance_min_mm` `0.35->0.60` |
| `cnc_alu` 6061 最小壁厚 / 内圆角 / 公差 / 导热 (`A02`/`A18`/`C02`) | `1.0`（推 `1.5`）/ `R1.0` / `0.05` / `167.0` | `mm` / `W/(m·K)` | `jlc_cnc_low_cost_39004_2026-12-08.html` / `jlc-cnc.com` / `jlc-bbs 149036` | `部分核对(余项待补)` | 39004 (2026-04-21 更新) 第一/四/五条：金属壁厚建议 `>=0.8mm`（最小 `0.5mm`）；内 R 公式 `R=(H/10)+0.5`；未标注图默认公差 `±0.1mm`, 2026-12-08 | `1.0mm` 与 `A18` 深径比 `<=4.0` 安全保守；需标注：`±0.05mm` 须出 2D 图纸要求，默认不标注按 `±0.1mm`。待补 `jlc-cnc.com` 能力表 |
| `injection_mold` 壁厚 / 拔模角 / 公差 (`A01`/`A04`/`A05`) | `1.2–3.5` / 外 `1.0°` 内 `0.5°` / `0.10` | `mm` / `deg` | 通用注塑 DFM 指南 / 嘉立创机械结构规范（若有） | `工程经验默认(无官方唯一值)` | — | 通用 ABS/PC 注塑结构规范默认值 |
| PCB 常规能力：最小线宽/线距/钻孔 (`B04`) | `0.127` / `0.127` / `0.20` | `mm` | `jlc_pcb_vtechnology_2026-12-08.html` | `一致(保守裕量)` | 嘉立创 PCB 加工能力表（2026-12-08）：1oz 双面板 `0.10/0.10mm (4mil)`、多层板 `0.09/0.09mm (3.5mil)`、推荐最小钻孔 `>=0.20mm`（极限 `0.15mm`） | `0.127mm (5mil)` 与 `0.20mm` 稳妥覆盖常规单/双/多层板能力 |
| PCB 器件到板边 / 安装孔边距 (`B01`/`B09`) | 孔到边 `>=1.5`；铣削边 `>=0.3(推0.5)`；V-cut `>=1.5`；邮票孔 `>=1.0` | `mm` | `jlc_pcb_vtechnology_2026-12-08.html` | `一致(区分铜箔与器件本体)` | `vtechnology` 成品栏：锣边走线焊盘距边 `>=0.2mm`（公差 `±0.2mm`）；V 割走线焊盘距边 `>=0.4mm`（公差 `±0.4mm`）；邮票孔非连接处 `>=0.2mm` | 官方值为**铜箔/焊盘**下限，本求解器对**3D 器件本体**抬升至 `0.3/1.5/1.0mm` 避免分板应力损件；另板厚 `>=1.0mm` 公差为 `±10%` |
| FPC 软板参数（异常拦截与扩展边界参考） | 当前 `FPC` 触发 `ERR_UNSUPPORTED_BOARD_GEOMETRY` | `—` | `jlc_pcb_vtechnology_2026-12-08.html` | `一致` | `vtechnology` 含完整「嘉立创 FPC 加工能力和工艺参数表」（1/2/4 层、0.07–0.24mm 基材、补强公差） | 已收齐 FPC 能力表，支撑异常分类边界 |

### 3.3 器件 Datasheet / 接插件 / 导热垫（对应 `04_datasheets/`）

> **采集纪律补充**：① `C9900xxxxxx` 为立创 EDA 内部/定制映射号，在立创商城搜不到时改搜具体型号（如 `MX128-5.08-2P` / `KF128-5.08-2P`）；② 遇百页级系列参考手册（Family RM）或总成大 PDF 勿整本放入，仅用浏览器 `Ctrl+P -> 指定页码` 保留极限参数/热阻/封装尺寸 2~3 页即可。

| 器件 / 部件类别 | 关注参数 | 目标来源 | 核对状态 | 实际文件 / 页码 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `C15077` (`L7805CD2T-TR`, D²PAK LDO) | `RθJC=3 °C/W`、`RθJA=62.5 °C/W`、`T_OP=0–125 °C`、`A=4.40–4.60 mm` | `04_datasheets/` 本地官方规格书 | `已核对(本地PDF)` | `C15077_线性稳压器(LDO)_L7805CD2T-TR_规格书_WJ64271.PDF` (ST `DS0422 Rev 36`, p.4 Table 1-2, p.43/45 Table 23-24) | 已严格区分 `RθJC=3 °C/W` 与 JEDEC `RθJA=62.5 °C/W`；`DPAK` 为 `8/100 °C/W`，`TO-220` 为 `5/50 °C/W` |
| `C30035396` (`TJA1050T/CM`, SO8 CAN) | `T_vj_max=+150 °C`、`Rθ(vj-a)=145–160 K/W`、`Rθ(vj-s)=50 K/W` | NXP Datasheet（在线核对） | `已核对(Web)` | — | NXP 旧版未单列独立 `RθJC`，以 `Rθ(vj-s)=50 K/W` 与 `T_vj=150 °C` 作热安全边界参考 |
| 导热硅胶垫（Laird `Tflex 300` 系列） | `k=1.2 W/(m·K)` (ASTM D5470)、`25 Shore 00`、`-40~160 °C`、`0.5–5.0 mm`、`50 psi` 下压缩率 `>50%` | Laird Datasheet（在线核对） | `已核对(Web)` | — | 支撑 `D03` 压缩率区（`15%–35%` 默认对应温和预紧力区间） |
| 案例 1/2/3 其余功率管 / MCU / 接插件（Type-C / XT30 / CAN 端子） | `RθJC`、`T_j_max`、`plug_reach_depth_mm`、本体包络 | 精简 PDF（仅 2-3 页）/ 立创 STEP | `待按需补齐` | — | `BLDC_Controller`、`示例工程_3D外壳设计.eprj2` 已提供实板尺寸；`01_eprj3_samples/` 中 4 个 `.epro2` 解包为 `.epru`+`project2.json`（无 `.epcb2`），后续 P7 若需测试需在客户端另存为 `.eprj3` |

### 3.4 赛道规则与竞品对标（对应 `05_competition/`）

| 材料项 | 目标 URL | 核对状态 | 本地文件 | 核心关注点 |
| :--- | :--- | :--- | :--- | :--- |
| AI 工具生态热身赛活动页 & FAQ | `oshwhub.com/activities/ai-hardware-tool-ecosystem` / `article/article_lmhssouw` | `已核对(本地PDF)` | `05_competition/嘉立创EDA AI驱动硬件开发工具生态热身赛｜最高奖金10万元.pdf` (8 pp.) & `EDA AI工具开发生态热身赛FAQ - EDA开源硬件平台.pdf` (10 pp., 更新于 `2026-12-07 16:23:58`) | 赛期 `2026-12-03 – 2027-02-12`；个人报名；**唯一托管 GitHub 公开仓**（禁止部分闭源、需连续 Commit/PR、中文 `README.md`、验收指标表、`>=3` 可运行测试案例、含条件变更与异常处理的真实演示视频）；**必带标签 `#嘉立创EDA AI生态热身赛`**；工具生态赛道要求离大模型可独立使用且多模型加分；CLI 内置于桌面客户端，不可直接拉取开源广场工程 |
| 竞品参考：`easyboard` | `github.com/gjjjjjjjjjy/easyboard` | `已核对(本地仓库)` | `02_easyeda_api/easyboard/README.md` | 聚焦 **1–2 层 MCU 板从自然语言到原理图/ngspice/PCB 布局布线发版 + 固件计划**；**与 `MechEDA-Sync` 差异化明确**：我方聚焦 **PCB↔外壳机电热双向耦合 + `build123d` `0.00 mm³` 零干涉 + 分基准公差链/热阻网络 + `.eprj3` 分层安全回写** |
