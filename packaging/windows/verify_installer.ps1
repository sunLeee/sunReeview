# Install the sunReeview installer silently into a temporary folder, run the installed
# bundle, uninstall it and check that the folder is gone. Used by CI (windows-latest); there is
# no Windows machine to try this on, so every failure throws and fails the job.
#
#   packaging\windows\verify_installer.ps1 -Installer <Setup.exe> -Version 0.1.0 -SmokeScript scripts\smoke_bundle.py
param(
    [Parameter(Mandatory = $true)][string]$Installer,
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$SmokeScript
)

$ErrorActionPreference = 'Stop'

$installerPath = (Resolve-Path $Installer).Path
$smokePath = (Resolve-Path $SmokeScript).Path
$base = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }
$installDir = Join-Path $base 'sr-installed'
$setupLog = Join-Path $base 'sr-setup.log'
if (Test-Path $installDir) { throw "the install folder already exists: $installDir" }

Write-Host "Installing $installerPath into $installDir"
$setup = Start-Process -FilePath $installerPath -Wait -PassThru -ArgumentList @(
    '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$installDir`"", "/LOG=`"$setupLog`""
)
if ($setup.ExitCode -ne 0) {
    if (Test-Path $setupLog) { Get-Content $setupLog -Tail 40 }
    throw "the installer exited with code $($setup.ExitCode)"
}

$window = Join-Path $installDir 'sunReeview.exe'
$cli = Join-Path $installDir 'sunreeview-cli.exe'
foreach ($file in @($window, $cli)) {
    if (-not (Test-Path $file)) { throw "missing after install: $file" }
}

$actual = (& $cli --version | Out-String).Trim()
Write-Host "got: $actual"
if ($actual -ne "sunreeview $Version") { throw "expected 'sunreeview $Version' but got '$actual'" }

uv run --no-sync python $smokePath $cli
if ($LASTEXITCODE -ne 0) { throw "smoke_bundle.py failed with exit code $LASTEXITCODE" }

$uninstaller = Join-Path $installDir 'unins000.exe'
if (-not (Test-Path $uninstaller)) { throw "no uninstaller: $uninstaller" }
Write-Host 'Uninstalling'
Start-Process -FilePath $uninstaller -Wait -ArgumentList @(
    '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
) | Out-Null
# The uninstaller copies itself to a temporary folder and the first process may return
# before the files are removed, so wait for the folder to disappear.
$deadline = (Get-Date).AddSeconds(90)
while ((Test-Path $installDir) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Seconds 2 }
if (Test-Path $installDir) {
    Get-ChildItem $installDir -Recurse | Select-Object -First 20 FullName
    throw "the install folder is still there after uninstalling: $installDir"
}
Write-Host 'Install, run and uninstall passed'
