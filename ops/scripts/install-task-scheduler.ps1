param(
  [ValidateRange(1, 60)]
  [int]$IntervalMinutes = 1,
  [switch]$UpdateOnly,
  [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_scheduler-common.ps1")

$taskName = "XiaoXie3-Automation"
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
$wasDisabled = $existing -and $existing.State -eq "Disabled"
if ($UpdateOnly -and -not $existing) {
  Write-Host "Scheduled task is not installed; configuration was saved only."
  exit 0
}

$runner = Join-Path $PSScriptRoot "run-task-scheduler.ps1"
$python = Resolve-SchedulerPython
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (Test-Path $pythonw) {
  $action = New-ScheduledTaskAction -Execute $pythonw `
    -Argument '-m xiaoxie3.scheduler tick' -WorkingDirectory $SchedulerBackendDir
} else {
  $actionArguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}"' -f $runner
  $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $actionArguments
}
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
  -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
  -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun `
  -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal `
  -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) `
  -LogonType Interactive -RunLevel Limited

if ($WhatIf) {
  Write-Host "[WhatIf] Register or update $taskName with a $IntervalMinutes minute interval."
  exit 0
}

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Description "XiaoXie 3.0 task scheduler" -Force | Out-Null
if ($UpdateOnly -and $wasDisabled) {
  Disable-ScheduledTask -TaskName $taskName | Out-Null
}
Write-Host "$taskName installed or updated with a $IntervalMinutes minute interval."
if (-not $UpdateOnly) {
  exit (Invoke-SchedulerCommand @("enable"))
}
