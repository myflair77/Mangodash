[CmdletBinding()]
param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$venvPy = Join-Path $root '.venv\Scripts\python.exe'
$pyInstaller = Join-Path $root '.venv\Scripts\pyinstaller.exe'

if (!(Test-Path $venvPy)) {
    throw "Virtual environment not found. Run: python -m venv .venv && .venv\Scripts\pip.exe install -r requirements.txt"
}

Write-Host "[1/3] Generating icons..." -ForegroundColor Cyan
& $venvPy (Join-Path $root 'scripts\make_icon.py')

Write-Host "[2/3] Building MangoDash.exe via PyInstaller..." -ForegroundColor Cyan
Push-Location $root
try {
    & $pyInstaller `
        --noconfirm `
        --clean `
        --windowed `
        --onedir `
        --name MangoDash `
        --icon "assets\MangoDash.ico" `
        --paths "src" `
        --add-data "src\ui;src\ui" `
        --add-data "assets;assets" `
        --collect-submodules "webview" `
        --hidden-import "clr_loader" `
        --hidden-import "pythonnet" `
        "src\main.py"

    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
    Write-Host "Built executable: $root\dist\MangoDash\MangoDash.exe" -ForegroundColor Green

    if (-not $SkipInstaller) {
        Write-Host "[3/3] Checking Inno Setup (ISCC.exe)..." -ForegroundColor Cyan
        $isccCandidates = @(@(
            (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe"
        ) | Where-Object { $_ -and (Test-Path $_) })

        if ($isccCandidates.Count -gt 0) {
            $iscc = $isccCandidates[0]
            $appVer = (& $venvPy -c "import sys; sys.path.insert(0, r'$root\src'); from version import APP_VERSION; print(APP_VERSION)").Trim()
            & $iscc "/DMyAppVersion=$appVer" (Join-Path $root 'installer.iss')
            if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }
            Write-Host "Built installer: $root\release\MangoDash-Setup-$appVer.exe" -ForegroundColor Green
        } else {
            Write-Warning "Inno Setup (ISCC.exe) is not installed. Portable build is ready at dist\MangoDash\MangoDash.exe."
            Write-Host "To build MangoDash-Setup-0.1.0.exe, install Inno Setup: winget install JRSoftware.InnoSetup" -ForegroundColor Yellow
        }
    }
} finally {
    Pop-Location
}
