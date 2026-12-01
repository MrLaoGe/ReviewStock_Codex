$ErrorActionPreference = "Stop"

$threeRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$utf8Strict = [System.Text.UTF8Encoding]::new($false, $true)

$targetItems = @(
    "README.md",
    "index.html",
    "apps",
    "ops",
    "docs",
    "data\skills\current",
    "data\tools"
)

$textExtensions = @(
    ".css", ".csv", ".html", ".js", ".json", ".jsonl", ".md", ".ps1",
    ".py", ".toml", ".ts", ".tsx", ".txt", ".yaml", ".yml"
)

$excludedSegments = @(
    "\node_modules\",
    "\dist\",
    "\build\",
    "\runtime\",
    "\__pycache__\",
    "\.pytest_cache\",
    "\.mypy_cache\"
)

function New-TextFromCodePoints {
    param([int[]]$CodePoints)

    return -join ($CodePoints | ForEach-Object { [char]$_ })
}

function New-MojibakeMarker {
    param([int[]]$CodePoints)

    $text = New-TextFromCodePoints $CodePoints
    try {
        return [System.Text.Encoding]::GetEncoding(936).GetString(
            [System.Text.Encoding]::UTF8.GetBytes($text)
        )
    }
    catch {
        return $null
    }
}

$sourcePhrases = @(
    @(0x5c0f, 0x87f9),       # xiaoxie
    @(0x540e, 0x7aef),       # backend
    @(0x524d, 0x7aef),       # frontend
    @(0x76d1, 0x63a7),       # monitor
    @(0x81ea, 0x52a8),       # automation
    @(0x4efb, 0x52a1),       # task
    @(0x811a, 0x672c),       # script
    @(0x7f3a, 0x5931),       # missing
    @(0x83b7, 0x53d6),       # get/fetch
    @(0x90e8, 0x5206),       # partial
    @(0xff1a),               # fullwidth colon
    @(0xff1b),               # fullwidth semicolon
    @(0x3002)                # ideographic full stop
)

$mojibakePatterns = New-Object System.Collections.Generic.List[string]
foreach ($phrase in $sourcePhrases) {
    $marker = New-MojibakeMarker $phrase
    if (-not [string]::IsNullOrWhiteSpace($marker)) {
        $mojibakePatterns.Add($marker)
    }
}
$mojibakePatterns.Add(([char]0x20AC).ToString())

function Test-ExcludedPath {
    param([string]$Path)

    $normalized = $Path.Replace("/", "\")
    foreach ($segment in $excludedSegments) {
        if ($normalized.Contains($segment)) {
            return $true
        }
    }
    return $false
}

function Get-TextFiles {
    foreach ($item in $targetItems) {
        $path = Join-Path $threeRoot $item
        if (-not (Test-Path $path)) {
            continue
        }

        $resolved = Get-Item -LiteralPath $path
        if ($resolved.PSIsContainer) {
            Get-ChildItem -LiteralPath $resolved.FullName -Recurse -File |
                Where-Object {
                    ($textExtensions -contains $_.Extension.ToLowerInvariant()) -and
                    -not (Test-ExcludedPath $_.FullName)
                }
        }
        elseif ($textExtensions -contains $resolved.Extension.ToLowerInvariant()) {
            $resolved
        }
    }
}

$issues = New-Object System.Collections.Generic.List[string]

foreach ($file in Get-TextFiles) {
    try {
        $text = [System.IO.File]::ReadAllText($file.FullName, $utf8Strict)
    }
    catch {
        $issues.Add("$($file.FullName): invalid UTF-8 bytes")
        continue
    }

    if ($text.Contains([char]0xFFFD)) {
        $issues.Add("$($file.FullName): contains U+FFFD replacement character")
    }

    if ([regex]::IsMatch($text, "[\uE000-\uF8FF]")) {
        $issues.Add("$($file.FullName): contains private-use characters often produced by mojibake")
    }

    foreach ($pattern in $mojibakePatterns) {
        if ($text.Contains($pattern)) {
            $issues.Add("$($file.FullName): possible mojibake marker")
        }
    }
}

if ($issues.Count -gt 0) {
    Write-Host "Encoding check failed:" -ForegroundColor Red
    $issues | Sort-Object -Unique | ForEach-Object { Write-Host " - $_" }
    exit 1
}

Write-Host "Encoding check passed: active 3.0 text files are strict UTF-8 and no mojibake markers were found." -ForegroundColor Green
