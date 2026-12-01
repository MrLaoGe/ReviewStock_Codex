param(
  [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BootstrapScript = Join-Path $ScriptDir "bootstrap.ps1"
$StartScript = Join-Path $ScriptDir "start-xiaoxie.ps1"

& $BootstrapScript -BackendOnly
& $StartScript

if ($NoBrowser) {
  exit 0
}
