# Build the Windows ZIP with PowerShell.
# -NoPause skips the final prompt.
# -OutDir sets the output directory (default: .\release).
# -InstallTo also copies KeyPulse.exe to an existing folder.
param(
    [switch]$NoPause,
    [string]$OutDir,
    [string]$InstallTo
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# Keep this version in sync with version_info.txt.
$Version = "1.1.0"

# Stage the archive under TEMP before writing the ZIP.
if (-not $OutDir) { $OutDir = Join-Path $PSScriptRoot "release" }
$StageRoot = Join-Path $env:TEMP "KeyPulse_build_$Version"
$WinStage  = Join-Path $StageRoot "KeyPulse_v$Version"
$WinZip    = Join-Path $OutDir "KeyPulse_v${Version}_Windows_x64.zip"

function New-Zip($SourceDir, $ZipPath) {
    # Compress-Archive on PowerShell 5.1 uses backslashes in ZIP entries.
    Remove-Item -LiteralPath $ZipPath -Force -ErrorAction SilentlyContinue
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $SourceDir, $ZipPath, [System.IO.Compression.CompressionLevel]::Optimal, $true)
}

Write-Host "[1/6] Checking the environment..." -ForegroundColor Cyan
$Py = $null
foreach ($c in @("python", "py")) {
    if (Get-Command $c -ErrorAction SilentlyContinue) { $Py = $c; break }
}
if (-not $Py) { throw "Python not found. Install Python 3.11+ and tick 'Add to PATH'." }
& $Py -c "import PyInstaller, PySide6" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Missing dependencies, installing requirements.txt ..." -ForegroundColor Yellow
    & $Py -m pip install -r requirements.txt
}
if ((Get-Content "version_info.txt" -Raw) -notmatch [regex]::Escape($Version)) {
    throw "version_info.txt does not say $Version. Sync the two before building."
}

Write-Host "[2/6] Running the tests..." -ForegroundColor Cyan
$env:PYTHONPATH = $PSScriptRoot
foreach ($t in @("tests\test_core.py", "tests\test_lighting.py", "tests\test_gallery.py",
                 "tests\test_i18n.py")) {
    & $Py $t
    if ($LASTEXITCODE -ne 0) { throw "Tests failed: $t -- build aborted." }
}

Write-Host "[3/6] Closing any running KeyPulse..." -ForegroundColor Cyan
Get-Process KeyPulse -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 800

Write-Host "[4/6] Building the exe (1-3 minutes)..." -ForegroundColor Cyan
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $Py -m PyInstaller --noconfirm --clean KeyPulseOnefile.spec
$Exe = Join-Path $PSScriptRoot "dist\KeyPulse.exe"
if (-not (Test-Path $Exe)) { throw "Build failed: dist\KeyPulse.exe was not produced." }

Write-Host "[5/6] Staging the Windows zip..." -ForegroundColor Cyan
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
Remove-Item -Recurse -Force $StageRoot -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $WinStage -Force | Out-Null
Copy-Item $Exe                         $WinStage -Force
Copy-Item ".\docs\USER_GUIDE.zh-CN.txt" $WinStage -Force
Copy-Item ".\THIRD_PARTY_NOTICES.txt"  $WinStage -Force
Copy-Item ".\LICENSE"                  $WinStage -Force
New-Zip $WinStage $WinZip
Remove-Item -Recurse -Force $StageRoot

# Copy the executable before removing dist.
$Installed = $null
if ($InstallTo) {
    if (-not (Test-Path -LiteralPath $InstallTo)) {
        throw "-InstallTo folder does not exist: $InstallTo"
    }
    $Installed = Join-Path $InstallTo "KeyPulse.exe"
    Copy-Item $Exe $Installed -Force
    Write-Host "  installed to $Installed"
}

Write-Host "[6/6] Cleaning up..." -ForegroundColor Cyan
# Remove older KeyPulse packages from the output directory.
Get-ChildItem -LiteralPath $OutDir -Filter "KeyPulse_v*.zip" |
    Where-Object { $_.Name -notlike "*_v${Version}_*" } |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force; Write-Host "  removed old $($_.Name)" }
Remove-Item -Recurse -Force build, dist, __pycache__, "tests\__pycache__" -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Done -- version $Version." -ForegroundColor Green
Write-Host "  $WinZip"
if ($Installed) { Write-Host "  $Installed" }
Write-Host ""
Write-Host "GitHub attaches the source archives to a release by itself;" -ForegroundColor DarkGray
Write-Host "upload this zip as the binary asset." -ForegroundColor DarkGray
Write-Host ""
Write-Host "Note: the build stopped any running KeyPulse. Reopen it to resume counting." -ForegroundColor Yellow
if (-not $NoPause) { Read-Host "Press enter to close" }
