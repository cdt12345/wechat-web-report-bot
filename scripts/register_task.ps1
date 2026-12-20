<#
.SYNOPSIS
  在 Windows 任务计划程序中注册一个每天定时运行 wechat-web-report-bot 的任务。

.DESCRIPTION
  到点后由系统拉起 `python -m app run --job <JobId>`，跑完即退出，比常驻 daemon 更省资源。
  wxauto / wechatauto 通道需要：任务运行时 Windows 已登录、桌面未锁屏、微信客户端已登录。

.EXAMPLE
  cd wechat-web-report-bot
  .\scripts\register_task.ps1 -JobId daily_demo -At 08:00

.EXAMPLE
  .\scripts\register_task.ps1 -JobId daily_demo -At 08:00 -Python "D:\venv\Scripts\python.exe"
#>
param(
    [Parameter(Mandatory = $true)][string]$JobId,
    [string]$At = "08:00",
    [string]$Config = "config.yaml",
    [string]$Python = "python",
    [string]$TaskName = "",
    [int]$TimeLimitMinutes = 10
)

$ErrorActionPreference = "Stop"

if (-not $TaskName) { $TaskName = "WeChatWebReport-$JobId" }

$projectRoot = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $projectRoot $Config

if (-not (Test-Path -LiteralPath $configPath)) {
    throw "找不到配置文件：$configPath（先在项目根目录执行 python -m app init）"
}

$action = New-ScheduledTaskAction `
    -Execute $Python `
    -Argument "-m app run --config `"$configPath`" --job $JobId" `
    -WorkingDirectory $projectRoot

$trigger = New-ScheduledTaskTrigger -Daily -At $At

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes $TimeLimitMinutes) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "wechat-web-report-bot 定时任务：$JobId（每天 $At）" `
    -Force | Out-Null

Write-Host "已注册计划任务：$TaskName（每天 $At 运行 job: $JobId）"
Write-Host "提示：请在到点时保持 Windows 已登录、桌面未锁屏、微信客户端已登录（wxauto / wechatauto 通道）。"
Write-Host "立即试跑：Start-ScheduledTask -TaskName `"$TaskName`""
Write-Host "取消注册：Unregister-ScheduledTask -TaskName `"$TaskName`" -Confirm:`$false"
