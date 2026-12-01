$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")
$taskName = "XiaoXie3-Automation"
if (-not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)) {
  & (Join-Path $PSScriptRoot "install-task-scheduler.ps1")
  exit $LASTEXITCODE
}
Enable-ScheduledTask -TaskName $taskName | Out-Null
exit (Invoke-SchedulerCommand @("enable"))
