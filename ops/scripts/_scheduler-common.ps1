$SchedulerScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SchedulerAppRoot = Resolve-Path (Join-Path $SchedulerScriptDir "..\..")
$SchedulerBackendDir = Join-Path $SchedulerAppRoot "apps\backend"
$SchedulerBundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$env:PYTHONPATH = $SchedulerBackendDir
$env:PYTHONIOENCODING = "utf-8"

function Test-SchedulerPythonModule([string]$Exe, [string]$ModuleName) {
  try {
    & $Exe -c "import $ModuleName" *> $null
    return $LASTEXITCODE -eq 0
  } catch {
    return $false
  }
}

function Resolve-SchedulerPython {
  $candidates = @()
  if ($env:XIAOXIE3_PYTHON) { $candidates += $env:XIAOXIE3_PYTHON }
  $systemPython = Get-Command python -ErrorAction SilentlyContinue
  if ($systemPython) { $candidates += $systemPython.Source }
  if (Test-Path $SchedulerBundledPython) { $candidates += $SchedulerBundledPython }
  foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (Test-SchedulerPythonModule $candidate "xiaoxie3") { return $candidate }
  }
  if ($candidates.Count -gt 0) { return $candidates[0] }
  return "python"
}

function Invoke-SchedulerCommand([string[]]$Arguments) {
  $python = Resolve-SchedulerPython
  Push-Location $SchedulerBackendDir
  try {
    & $python -m xiaoxie3.scheduler @Arguments | Out-Host
    $exitCode = $LASTEXITCODE
    return $exitCode
  } finally {
    Pop-Location
  }
}
