# Build the sunReeview installer with Inno Setup. Used by CI (windows-latest); not run on a Mac.
#
#   packaging\windows\build_installer.ps1 -Version 0.1.0 -BundleDir build-output\dist\sunreeview -OutDir installer-files [-RequireKorean]
#
# -RequireKorean fails the build when this Inno Setup has no Korean.isl (the release must not
# silently ship an English-only wizard to Korean learners); without it that is only a warning.
#
# Inno Setup is installed with Chocolatey only when the runner does not have it.
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$BundleDir,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [switch]$RequireKorean
)

$ErrorActionPreference = 'Stop'

function Find-Iscc {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $found = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($found) { return $found }
    $command = Get-Command iscc -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

$iscc = Find-Iscc
if (-not $iscc) {
    choco install innosetup -y --no-progress
    if ($LASTEXITCODE -ne 0) { throw "choco install innosetup failed with exit code $LASTEXITCODE" }
    $iscc = Find-Iscc
    if (-not $iscc) { throw 'ISCC.exe was not found after installing Inno Setup' }
}
Write-Host "Using $iscc"

$script = Join-Path $PSScriptRoot 'sunReeview.iss'
$bundle = (Resolve-Path $BundleDir).Path
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$out = (Resolve-Path $OutDir).Path

& $iscc "/DMyAppVersion=$Version" "/DMyBundleDir=$bundle" "/O$out" $script | Tee-Object -Variable compilerLog
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
if (($compilerLog | Out-String) -match 'Korean\.isl was not found') {
    if ($RequireKorean) { throw 'Korean.isl is missing in this Inno Setup: the installer would be English only' }
    Write-Host '::warning::Korean.isl is missing in this Inno Setup: the installer is English only'
}

$installer = Join-Path $out "sunReeview-Setup-$Version-win-x64.exe"
if (-not (Test-Path $installer)) { throw "the installer was not written: $installer" }
Write-Host "Built $installer"
