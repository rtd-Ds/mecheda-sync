<#
.SYNOPSIS
    MechEDA-Sync 参考资料自动采集辅助脚本（在本地有外网权限的 PowerShell 中执行）。
.DESCRIPTION
    1. 自动克隆官方与竞品 GitHub 仓库至 docs/references/02_easyeda_api/
    2. 自动下载可直连的官方 Markdown / PDF / 静态工艺页面并附加日期后缀
    3. 自动检索本机已安装的 LCEDA-Pro 工程文件（.eprj3 / .eprj2）并导出清单
    4. 调用本机 lceda-pro CLI 导出内置权威 API / Format 文档索引
#>

[CmdletBinding()]
param(
    [switch]$SkipGitClone,
    [switch]$SkipWebDownload,
    [switch]$SkipLocalScan
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:GIT_TERMINAL_PROMPT = "0"
$env:GCM_INTERACTIVE = "never"
$RefRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Today = Get-Date -Format "yyyy-MM-dd"

Write-Host "=== MechEDA-Sync 参考资料采集 ($Today) ===" -ForegroundColor Cyan
Write-Host "目标根目录: $RefRoot"

# 1. 克隆官方与竞品仓库到 02_easyeda_api/
if (-not $SkipGitClone) {
    $ApiDir = Join-Path $RefRoot "02_easyeda_api"
    $Repos = @(
        @{ Name = "easyeda-format-skill"; Url = "https://github.com/easyeda/easyeda-format-skill.git" },
        @{ Name = "easyeda-eprj3-format"; Url = "https://github.com/easyeda/easyeda-eprj3-format.git" },
        @{ Name = "easyeda-eprj3-skill"; Url = "https://github.com/easyeda/easyeda-eprj3-skill.git" },
        @{ Name = "easyeda-api-skill"; Url = "https://github.com/easyeda/easyeda-api-skill.git" },
        @{ Name = "extension-dev-skill"; Url = "https://github.com/easyeda/extension-dev-skill.git" },
        @{ Name = "electronic-design-skills-toolkit"; Url = "https://github.com/yufeiyufei888/electronic-design-skills-toolkit.git" },
        @{ Name = "easyboard"; Url = "https://github.com/gjjjjjjjjjy/easyboard.git" }
    )
    foreach ($repo in $Repos) {
        $dest = Join-Path $ApiDir $repo.Name
        if (Test-Path (Join-Path $dest ".git")) {
            Write-Host "[Git Pull] $($repo.Name)" -ForegroundColor Yellow
            git -C $dest pull --ff-only
        } else {
            Write-Host "[Git Clone] $($repo.Name)" -ForegroundColor Green
            git clone --depth 1 $repo.Url $dest
        }
    }
}

# 2. 下载可直连文档（动态 SPA 页面仍建议在浏览器 Ctrl+S / 打印为 PDF）
if (-not $SkipWebDownload) {
    $WebTargets = @(
        @{ Url = "https://prodocs.lceda.cn/docs/how-to-start-for-ai.md"; Out = "02_easyeda_api\how-to-start-for-ai_$Today.md" },
        @{ Url = "https://image.lceda.cn/files/LCEDA-Pro-Tutorial_v2.1.x.pdf"; Out = "02_easyeda_api\LCEDA-Pro-Tutorial_v2.1.x_$Today.pdf" },
        @{ Url = "https://prodocs.lceda.cn/cn/api/guide/cli.html"; Out = "02_easyeda_api\prodocs_cli_$Today.html" },
        @{ Url = "https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_drc.checkdetailed.html"; Out = "02_easyeda_api\pro-api.pcb_drc.checkdetailed_$Today.html" },
        @{ Url = "https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_manufacturedata.get3dfile.html"; Out = "02_easyeda_api\pro-api.pcb_manufacturedata.get3dfile_$Today.html" },
        @{ Url = "https://www.jlc.com/portal/vtechnology.html"; Out = "03_jlc_process\jlc_pcb_vtechnology_$Today.html" },
        @{ Url = "https://www.jlc.com/portal/q7i38752.html"; Out = "03_jlc_process\jlc_pcb_multilayer_q7i38752_$Today.html" },
        @{ Url = "https://www.jlc.com/portal/q7i61493.html"; Out = "03_jlc_process\jlc_pcb_trace_copper_q7i61493_$Today.html" },
        @{ Url = "https://www.jlc.com/portal/q7i27832.html"; Out = "03_jlc_process\jlc_3dp_design_q7i27832_$Today.html" },
        @{ Url = "https://jlc3dp.com/help/article/3d-printing-design-guideline"; Out = "03_jlc_process\jlc3dp_design_guideline_$Today.html" },
        @{ Url = "https://jlc3dp.com/help/article/PA12-HP-Nylon"; Out = "03_jlc_process\jlc3dp_pa12_hp_nylon_$Today.html" },
        @{ Url = "https://jlc3dp.com/hk/help/article/9000r---photosensitive-resin"; Out = "03_jlc_process\jlc3dp_9000r_resin_$Today.html" },
        @{ Url = "https://www.jlc-3dp.cn/technicalColumnsDetails/40026.html"; Out = "03_jlc_process\jlc3dp_cn_must_read_40026_$Today.html" },
        @{ Url = "https://www.jlc-3dp.cn/technicalColumnsDetails/60391.html"; Out = "03_jlc_process\jlc3dp_cn_ledo6060_60391_$Today.html" },
        @{ Url = "https://www.jlc.com/portal/server_guide_39004.html"; Out = "03_jlc_process\jlc_cnc_low_cost_39004_$Today.html" }
    )
    foreach ($item in $WebTargets) {
        $outPath = Join-Path $RefRoot $item.Out
        Write-Host "[Download] $($item.Url) -> $($item.Out)" -ForegroundColor Cyan
        try {
            Invoke-WebRequest -Uri $item.Url -OutFile $outPath -TimeoutSec 25 -Headers @{ "User-Agent" = "Mozilla/5.0" }
        } catch {
            Write-Warning "下载失败（可能需浏览器打开另存为 PDF/HTML）: $($item.Url) -> $($_.Exception.Message)"
        }
    }
}

# 3. 扫描本机 LCEDA-Pro 示例与工程 + 导出本机 CLI 文档索引
if (-not $SkipLocalScan) {
    $SampleIndex = Join-Path $RefRoot "01_eprj3_samples\local_discovered_projects_$Today.txt"
    $SearchRoots = @(
        "$env:USERPROFILE\Documents\LCEDA-Pro",
        "C:\Program Files",
        "$env:LOCALAPPDATA\Programs"
    ) | Where-Object { Test-Path $_ }

    Write-Host "[Local Scan] 检索本机 .eprj* 工程文件..." -ForegroundColor Green
    $Found = foreach ($root in $SearchRoots) {
        Get-ChildItem -Path $root -Filter "*.eprj*" -Recurse -ErrorAction SilentlyContinue |
            Select-Object FullName, Length, LastWriteTime
    }
    $Found | Format-Table -AutoSize | Out-String | Out-File -Encoding utf8 $SampleIndex
    Write-Host "已写入清单: $SampleIndex"

    $CliExe = Get-Command "lceda-pro" -ErrorAction SilentlyContinue
    if (-not $CliExe -and (Test-Path "D:\lceda-pro\lceda-pro\lceda-pro.exe")) {
        $CliExe = Get-Command "D:\lceda-pro\lceda-pro\lceda-pro.exe" -ErrorAction SilentlyContinue
    }
    if ($CliExe) {
        $CliPath = $CliExe.Source
        $ClientDocsDir = Join-Path (Split-Path -Parent $CliPath) "docs"
        $InstalledDocsDest = Join-Path $RefRoot "02_easyeda_api\installed_docs"
        if (Test-Path $ClientDocsDir) {
            New-Item -ItemType Directory -Force -Path $InstalledDocsDest | Out-Null
            Copy-Item -Path (Join-Path $ClientDocsDir "*.md") -Destination $InstalledDocsDest -Force
            Write-Host "[Installed Docs] 已复制客户端自带文档 -> $InstalledDocsDest" -ForegroundColor Green
        }
        Write-Host "[lceda-pro doc] 导出本机权威 CLI / API / 格式帮助..." -ForegroundColor Green
        & $CliPath --help | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_cli_help_$Today.txt")
        & $CliPath doc --help | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_doc_help_$Today.txt")
        & $CliPath doc api --help | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_doc_api_help_$Today.txt")
        & $CliPath doc api --class-name PCB_Drc | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_pcb_Drc_$Today.txt")
        & $CliPath doc api --class-name PCB_ManufactureData | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_pcb_ManufactureData_$Today.txt")
        & $CliPath doc api --search drc | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_doc_search_drc_$Today.txt")
        & $CliPath doc format --help | Out-String | Out-File -Encoding utf8 (Join-Path $RefRoot "02_easyeda_api\local_doc_format_help_$Today.txt")
    } else {
        Write-Warning "未在 PATH 或默认路径检测到 lceda-pro，跳过内置 doc 导出。"
    }
}

Write-Host "=== 采集完成！请将浏览器手动保存的 PDF/HTML/Datasheet 放入对应子目录，随后执行事实核对。 ===" -ForegroundColor Cyan
