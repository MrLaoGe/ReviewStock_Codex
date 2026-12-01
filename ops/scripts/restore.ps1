param(
  [Parameter(Mandatory = $true)]
  [string]$BackupDir
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$BackupPath = Resolve-Path $BackupDir

Write-Host "从备份恢复到 3.0 独立盒体：$BackupPath"

$stockPool = Join-Path $BackupPath "review_stock_pool.xlsx"
if (Test-Path $stockPool) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "data\stock") | Out-Null
  Copy-Item -Path $stockPool -Destination (Join-Path $AppRoot "data\stock\review_stock_pool.xlsx") -Force
}

$config = Join-Path $BackupPath "config.local.json"
if (Test-Path $config) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "config") | Out-Null
  Copy-Item -Path $config -Destination (Join-Path $AppRoot "config\config.local.json") -Force
}

$token = Join-Path $BackupPath "token.json"
if (Test-Path $token) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "config") | Out-Null
  Copy-Item -Path $token -Destination (Join-Path $AppRoot "config\token.json") -Force
}

$tools = Join-Path $BackupPath "tools"
if (Test-Path $tools) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "data") | Out-Null
  Copy-Item -Path $tools -Destination (Join-Path $AppRoot "data") -Recurse -Force
}

$runtime = Join-Path $BackupPath "runtime"
if (Test-Path $runtime) {
  Copy-Item -Path $runtime -Destination $AppRoot -Recurse -Force
}

$workspace = Join-Path $BackupPath "workspace"
if (Test-Path $workspace) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "data") | Out-Null
  Copy-Item -Path $workspace -Destination (Join-Path $AppRoot "data") -Recurse -Force
}

$skills = Join-Path $BackupPath "current"
if (Test-Path $skills) {
  New-Item -ItemType Directory -Force -Path (Join-Path $AppRoot "data\skills") | Out-Null
  Copy-Item -Path $skills -Destination (Join-Path $AppRoot "data\skills") -Recurse -Force
}

Write-Host "恢复完成。"
