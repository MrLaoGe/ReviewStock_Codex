param(
  [ValidateSet("sqlite", "mysql")]
  [string]$DatabaseMode = "sqlite",
  [switch]$BackendOnly
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$BackendDir = Join-Path $AppRoot "apps\backend"
$FrontendDir = Join-Path $AppRoot "apps\frontend"
$RuntimeDir = Join-Path $AppRoot "runtime"
$ConfigExample = Join-Path $AppRoot "config\config.example.json"
$ConfigLocal = Join-Path $AppRoot "config\config.local.json"
$BundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$BundledNode = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
$BundledPnpm = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\bin\pnpm.cmd"
$NodeExe = if (Test-Path $BundledNode) { $BundledNode } else { $null }
$PnpmExe = if (Test-Path $BundledPnpm) { $BundledPnpm } else { $null }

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

New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null

if (-not (Test-Path $ConfigLocal)) {
  Copy-Item -Path $ConfigExample -Destination $ConfigLocal
}

$config = Get-Content -Path $ConfigLocal -Raw | ConvertFrom-Json
$config.database.mode = $DatabaseMode
$config | ConvertTo-Json -Depth 10 | Set-Content -Path $ConfigLocal -Encoding UTF8

Write-Host "Checking Python..."
& $PythonExe --version

Write-Host "Installing backend dependencies..."
& $PythonExe -m pip install -r (Join-Path $BackendDir "requirements.txt")

Write-Host "Initializing database..."
$env:PYTHONPATH = $BackendDir
& $PythonExe -c "from xiaoxie3.database import create_session_factory; create_session_factory(); print('database initialized')"

if (-not $BackendOnly) {
  if ($NodeExe) {
    Write-Host "Checking Node..."
    & $NodeExe --version
  } elseif (Get-Command node -ErrorAction SilentlyContinue) {
    Write-Host "Checking Node..."
    node --version
  } else {
    Write-Warning "Node is not available. Skipping frontend dependency install."
    Write-Host "XiaoXie 3.0 backend bootstrap completed."
    exit 0
  }

  Write-Host "Installing frontend dependencies..."
  Push-Location $FrontendDir
  if (Get-Command npm.cmd -ErrorAction SilentlyContinue) {
    npm.cmd install
  } elseif (Get-Command npm -ErrorAction SilentlyContinue) {
    npm install
  } elseif ($PnpmExe) {
    & $PnpmExe install
  } else {
    Write-Warning "npm/pnpm is not available. Skipping frontend dependency install."
  }
  Pop-Location
}

Write-Host "XiaoXie 3.0 bootstrap completed."
