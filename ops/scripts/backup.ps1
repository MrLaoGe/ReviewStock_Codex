param(
  [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$RepoRoot = $AppRoot
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (-not $OutputDir) {
  $OutputDir = Join-Path $AppRoot "runtime\backups\$timestamp"
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$items = @(
  "data\stock\review_stock_pool.xlsx",
  "config\config.local.json",
  "config\token.json",
  "data\tools",
  "data\workspace",
  "runtime",
  "data\skills\current"
)

foreach ($item in $items) {
  $source = Join-Path $RepoRoot $item
  if (Test-Path $source) {
    Copy-Item -Path $source -Destination $OutputDir -Recurse -Force
  }
}

Write-Host "备份完成：$OutputDir"
