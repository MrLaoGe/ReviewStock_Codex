param(
  [switch]$Full
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")
if ($Full) {
  exit (Invoke-SchedulerCommand @("status"))
}
exit (Invoke-SchedulerCommand @("status", "--compact"))
