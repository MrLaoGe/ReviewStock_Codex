param([switch]$WhatIf)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")
$taskName = "XiaoXie3-Automation"
if ($WhatIf) {
  Write-Host "[WhatIf] Unregister $taskName."
  exit 0
}
Invoke-SchedulerCommand @("disable") | Out-Null
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}
Write-Host "$taskName unregistered."
