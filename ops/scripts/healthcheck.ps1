$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Resolve-Path (Join-Path $ScriptDir "..\..\apps\backend")
$BundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

function Test-PythonModule([string]$Exe, [string]$ModuleName) {
  try {
    & $Exe -c "import $ModuleName" *> $null
    return $LASTEXITCODE -eq 0
  } catch {
    return $false
  }
}

function Resolve-XiaoXiePython {
  $candidates = @()
  if ($env:XIAOXIE3_PYTHON) {
    $candidates += $env:XIAOXIE3_PYTHON
  }
  $systemPython = Get-Command python -ErrorAction SilentlyContinue
  if ($systemPython) {
    $candidates += $systemPython.Source
  }
  if (Test-Path $BundledPython) {
    $candidates += $BundledPython
  }

  foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (Test-PythonModule $candidate "fastapi") {
      return $candidate
    }
  }
  if ($candidates.Count -gt 0) {
    return ($candidates | Select-Object -First 1)
  }
  return "python"
}

$PythonExe = Resolve-XiaoXiePython

$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$env:PYTHONPATH = $BackendDir
$env:PYTHONIOENCODING = "utf-8"

function Write-Utf8Base64([string]$Text) {
  Write-Host ([System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($Text)))
}

Write-Utf8Base64 "5omn6KGM5bCP6J+5IDMuMCDlgaXlurfmo4Dmn6UuLi4="
Write-Host "Python: $PythonExe"
@'
from xiaoxie3.app import health
status = health()
print(status.model_dump_json(indent=2))
'@ | & $PythonExe -
