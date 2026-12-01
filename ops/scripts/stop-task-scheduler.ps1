$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")
$taskName = "XiaoXie3-Automation"
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
  Disable-ScheduledTask -TaskName $taskName | Out-Null
}
exit (Invoke-SchedulerCommand @("disable"))
