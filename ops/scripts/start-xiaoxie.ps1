param(
  [switch]$NoFrontend
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$BackendDir = Join-Path $AppRoot "apps\backend"
$FrontendDir = Join-Path $AppRoot "apps\frontend"
$RuntimeDir = Join-Path $AppRoot "runtime"
$LogsDir = Join-Path $AppRoot "logs"
$FrontendLog = Join-Path $RuntimeDir "frontend.log"
$BundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$BundledNode = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
$BundledPnpm = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\bin\pnpm.cmd"
$NodeExe = if (Test-Path $BundledNode) { $BundledNode } else { "node" }
$PnpmExe = if (Test-Path $BundledPnpm) { $BundledPnpm } else { $null }
$FrontendVite = Join-Path $FrontendDir "node_modules\vite\bin\vite.js"

New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null

$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$env:PYTHONPATH = $BackendDir
$env:PYTHONIOENCODING = "utf-8"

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

Write-Host ""
Write-Host "=========================================="
Write-Host "  小蟹 3.0 一键启动器"
Write-Host "=========================================="
Write-Host "程序目录：$AppRoot"
Write-Host "Python：$PythonExe"
Write-Host "后端地址：http://127.0.0.1:8130"
if (-not $NoFrontend) { Write-Host "前端地址：http://127.0.0.1:5173" }
Write-Host "运行日志：$LogsDir\YYYY-MM-DD-N.txt"
Write-Host ""
Write-Host "使用小蟹 3.0 时请保持这个窗口打开。"
Write-Host "关闭这个窗口会停止后端和前端服务。"
Write-Host "只关闭网页不会停止后端或前端服务。"
Write-Host ""
$ManagedProcesses = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()

function Get-PortOwner([int]$Port) {
  $connection = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($null -eq $connection) {
    return $null
  }
  $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
  return [pscustomobject]@{
    Port = $Port
    ProcessId = $connection.OwningProcess
    ProcessName = if ($process) { $process.ProcessName } else { "未知进程" }
  }
}

function Stop-PortOwners([object[]]$Owners) {
  $processIds = $Owners | Select-Object -ExpandProperty ProcessId -Unique
  foreach ($processId in $processIds) {
    $owner = $Owners | Where-Object { $_.ProcessId -eq $processId } | Select-Object -First 1
    Write-Host "正在结束 PID $processId（$($owner.ProcessName)），释放相关端口..."
    Stop-Process -Id $processId -Force -ErrorAction Stop
  }

  foreach ($owner in $Owners) {
    for ($i = 0; $i -lt 20; $i++) {
      Start-Sleep -Milliseconds 500
      if ($null -eq (Get-PortOwner $owner.Port)) {
        Write-Host "端口 $($owner.Port) 已释放。"
        break
      }
      if ($i -eq 19) {
        throw "端口 $($owner.Port) 释放超时，请手动关闭 PID $($owner.ProcessId) 后重试。"
      }
    }
  }
}

function Ensure-RequiredPortsFree([switch]$NoFrontend) {
  $requiredPorts = @(8130)
  if (-not $NoFrontend) {
    $requiredPorts += 5173
  }

  $owners = @()
  foreach ($port in $requiredPorts) {
    $owner = Get-PortOwner $port
    if ($null -ne $owner) {
      $owners += $owner
    }
  }

  if ($owners.Count -eq 0) {
    return
  }

  Write-Host ""
  Write-Host "[端口占用] 检测到小蟹前后端端口已被占用："
  foreach ($owner in $owners) {
    $serviceName = if ($owner.Port -eq 8130) { "后端" } elseif ($owner.Port -eq 5173) { "前端" } else { "未知服务" }
    Write-Host "  - $serviceName 端口 $($owner.Port)：PID $($owner.ProcessId)（$($owner.ProcessName)）"
  }
  Write-Host "同意释放后，将同时释放后端 8130 和前端 5173 当前占用进程。"
  $answer = Read-Host "是否强制释放并继续启动？请输入 y/n"
  if ($answer -notin @("y", "Y")) {
    throw "用户取消释放端口，启动已停止。"
  }

  Stop-PortOwners $owners
}

function Test-Port([int]$Port) {
  return $null -ne (Get-PortOwner $Port)
}

function Start-ManagedProcess([string]$Name, [string]$FilePath, [string[]]$Arguments, [string]$WorkingDirectory, [string]$LogPath = "", [hashtable]$Environment = @{}, [switch]$ShowInConsole) {
  foreach ($entry in $Environment.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable([string]$entry.Key, [string]$entry.Value, "Process")
  }

  $startOptions = @{
    FilePath = $FilePath
    WorkingDirectory = $WorkingDirectory
    ArgumentList = $Arguments
    NoNewWindow = $true
    PassThru = $true
  }
  if (-not $ShowInConsole) {
    if (-not $LogPath) {
      throw "$Name 未配置输出日志路径"
    }
    if (Test-Path $LogPath) {
      Remove-Item -LiteralPath $LogPath -Force
    }
    $errorLogPath = "$LogPath.err"
    if (Test-Path $errorLogPath) {
      Remove-Item -LiteralPath $errorLogPath -Force
    }
    $startOptions.RedirectStandardOutput = $LogPath
    $startOptions.RedirectStandardError = $errorLogPath
  }

  $process = Start-Process @startOptions
  $ManagedProcesses.Add($process)
  if ($ShowInConsole) {
    Write-Host "$Name 进程已启动。PID：$($process.Id)。日志将在当前窗口实时显示。"
  } else {
    Write-Host "$Name 进程已启动。PID：$($process.Id)。日志：$LogPath"
  }
  return $process
}

function Wait-Port([int]$Port, [string]$Name, [string]$LogPath) {
  for ($i = 0; $i -lt 60; $i++) {
    if (Test-Port $Port) {
      Write-Host "$Name 已就绪：http://127.0.0.1:$Port"
      return
    }
    Start-Sleep -Seconds 1
  }

  Write-Host "$Name 未能监听端口 $Port。日志：$LogPath"
  if (Test-Path $LogPath) {
    Get-Content -Path $LogPath -Tail 80
  }
  throw "$Name 启动失败"
}

function Stop-ManagedProcesses {
  foreach ($process in $ManagedProcesses) {
    try {
      if ($null -ne $process -and -not $process.HasExited) {
        Write-Host "正在停止 PID $($process.Id)..."
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
      }
    } catch {
      Write-Warning "停止 PID $($process.Id) 失败：$($_.Exception.Message)"
    }
  }
}

try {
  Write-Host "正在检查必要端口..."
  Ensure-RequiredPortsFree -NoFrontend:$NoFrontend

  Write-Host "正在启动后端：http://127.0.0.1:8130"
  Start-ManagedProcess "后端" $PythonExe @("-m", "xiaoxie3.main") $BackendDir "" @{
    PYTHONPATH = $BackendDir
    PYTHONIOENCODING = "utf-8"
  } -ShowInConsole | Out-Null
  Wait-Port 8130 "后端" ""

  if (-not $NoFrontend) {
    if (-not (Test-Path $FrontendVite)) {
      if ($PnpmExe) {
        Write-Host "正在安装前端依赖..."
        & $PnpmExe install | Tee-Object -FilePath $FrontendLog
      } else {
        throw "前端依赖缺失，并且 pnpm 不可用"
      }
    }

    Write-Host "正在启动前端：http://127.0.0.1:5173"
    Start-ManagedProcess "前端" $NodeExe @($FrontendVite, "--host", "127.0.0.1", "--port", "5173") $FrontendDir $FrontendLog | Out-Null
    Wait-Port 5173 "前端" $FrontendLog
    Start-Process "http://127.0.0.1:5173"
  }

  Write-Host ""
  Write-Host "小蟹 3.0 正在运行。"
  Write-Host "请保持这个启动窗口打开；关闭窗口会停止后端和前端。"
  Write-Host "可以自由关闭前端网页；只要这个窗口还在，服务就会继续运行。"
  Write-Host ""

  while ($true) {
    $exited = $ManagedProcesses | Where-Object { $_.HasExited } | Select-Object -First 1
    if ($null -ne $exited) {
      throw "托管进程 PID $($exited.Id) 异常退出，退出码：$($exited.ExitCode)"
    }
    Start-Sleep -Seconds 2
  }
} catch {
  Write-Host ""
  Write-Host "[异常] $($_.Exception.Message)" -ForegroundColor Red
  exit 1
} finally {
  Stop-ManagedProcesses
}
