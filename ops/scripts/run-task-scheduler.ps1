$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")
exit (Invoke-SchedulerCommand @("tick"))
