# `02_easyeda_api/` — 官方 API / CLI / `.eprj3` 格式与 Skill 仓库

> 本目录下克隆的外部仓库、PDF、HTML 等均已通过 [`.gitignore`](../../../.gitignore) 忽略，**仅本 `README.md` 受 Git 跟踪**。

## 一、 官方与社区 Git 仓库（建议直接 `git clone --depth 1` 到本目录）

- `easyeda-format-skill`（最新 V3 格式规范，源自 `easyeda-format.md`）：`https://github.com/easyeda/easyeda-format-skill`
- `easyeda-eprj3-format`（`.eprj3` 文件夹格式，源自 `easyeda-format.md`）：`https://github.com/easyeda/easyeda-eprj3-format`
- `easyeda-eprj3-skill`（若存在则一并拉取）：`https://github.com/easyeda/easyeda-eprj3-skill`
- `easyeda-api-skill`（API 技能包，含 `README.zh-Hans.md`）：`https://github.com/easyeda/easyeda-api-skill`
- `extension-dev-skill`（扩展开发，含 `recipes/pcb_manufacture_data.md`）：`https://github.com/easyeda/extension-dev-skill`
- `electronic-design-skills-toolkit`（社区字段约定参考）：`https://github.com/yufeiyufei888/electronic-design-skills-toolkit`
- `easyboard`（同赛道全流程 Agent 对标参考）：`https://github.com/gjjjjjjjjjy/easyboard`

## 二、 官方文档页面（建议导出 PDF 或 Markdown 快照放入本目录）

- **客户端自带离线文档**（实测位于 `D:\lceda-pro\lceda-pro\docs\`）：`cli-for-ai.md`、`easyeda-cli.md`、`easyeda-format.md`
- API 总入口（左栏检索符号名唯一依据）：`https://prodocs.lceda.cn/cn/api/reference/pro-api.html`
- `pcb_Drc.checkDetailed()`：`https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.checkdetailed.html`
- `pcb_ManufactureData.get3DFile()`：`https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_manufacturedata.get3dfile.html`
- CLI 命令行指南：`https://prodocs.lceda.cn/cn/api/guide/cli.html`
- AI 起步 Markdown 原文：`https://prodocs.lceda.cn/docs/how-to-start-for-ai.md`
- 官方教程 PDF：`https://image.lceda.cn/files/LCEDA-Pro-Tutorial_v2.1.x.pdf`

## 三、 本机 CLI 内置文档查询命令（最权威离线真值，须在非沙箱终端执行）

```powershell
lceda-pro --help | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_cli_help.txt
lceda-pro doc --help | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_doc_help.txt
lceda-pro doc api --class-name pcb_Drc | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_pcb_Drc.txt
lceda-pro doc api --class-name pcb_ManufactureData | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_pcb_ManufactureData.txt
lceda-pro doc api --search drc | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_doc_search_drc.txt
lceda-pro doc format --help | Out-File -Encoding utf8 docs\references\02_easyeda_api\local_doc_format_help.txt
```
