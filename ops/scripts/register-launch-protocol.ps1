param(
  [switch]$Unregister
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$LaunchScript = Join-Path $AppRoot "ops\scripts\launch-xiaoxie.ps1"
$ProtocolName = "xiaoxie3"
$ProtocolKey = "HKCU:\Software\Classes\$ProtocolName"

function Set-ProtocolEntry {
  New-Item -Path $ProtocolKey -Force | Out-Null
  New-ItemProperty -Path $ProtocolKey -Name '(default)' -Value "URL:$ProtocolName Protocol" -PropertyType String -Force | Out-Null
  New-ItemProperty -Path $ProtocolKey -Name 'URL Protocol' -Value '' -PropertyType String -Force | Out-Null
  New-Item -Path (Join-Path $ProtocolKey 'shell\open\command') -Force | Out-Null
  $command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$LaunchScript`" `"%1`""
  Set-ItemProperty -Path (Join-Path $ProtocolKey 'shell\open\command') -Name '(default)' -Value $command
}

if ($Unregister) {
  if (Test-Path $ProtocolKey) {
    Remove-Item -Path $ProtocolKey -Recurse -Force
  }
  Write-Host "Protocol unregistered: $ProtocolName"
  exit 0
}

Set-ProtocolEntry
Write-Host "Protocol registered: $ProtocolName"
Write-Host "Use: ${ProtocolName}://launch"
