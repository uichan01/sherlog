param(
    [Parameter(Mandatory)][ValidateSet('install', 'update', 'uninstall')][string]$Action,
    [Parameter(Mandatory)][string]$Target,
    [string]$Installer
)
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$allowedRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot '.build\tests')) + '\'
$installTarget = [IO.Path]::GetFullPath($Target)
if (-not $installTarget.StartsWith($allowedRoot, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Installer smoke target must be inside this checkout .build/tests.'
}
$registrations = @(Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' -ErrorAction SilentlyContinue |
    Get-ItemProperty | Where-Object DisplayName -EQ 'SHERLOG')
foreach ($registration in $registrations) {
    if (-not $registration.UninstallString.Contains($installTarget)) {
        throw 'Preserve the existing SHERLOG installation; test installation refused.'
    }
}
if ($Action -eq 'install' -and ((Test-Path -LiteralPath $installTarget) -or $registrations.Count)) {
    throw 'Initial smoke installation requires an unused target and no SHERLOG registration.'
}
if ($Action -eq 'uninstall') {
    $command = Join-Path $installTarget 'Uninstall SHERLOG.exe'
    if (-not (Test-Path -LiteralPath $command)) { throw 'Test uninstaller missing.' }
    $result = Start-Process -FilePath $command -ArgumentList "/S _?=$installTarget" -PassThru -Wait -WindowStyle Hidden
    if ($result.ExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $installTarget 'SHERLOG.exe'))) {
        throw 'Test uninstall failed.'
    }
} else {
    if ($Action -eq 'update' -and -not (Test-Path -LiteralPath (Join-Path $installTarget 'SHERLOG.exe'))) {
        throw 'Update smoke requires the existing test application.'
    }
    $setup = (Resolve-Path -LiteralPath $Installer).Path
    $result = Start-Process -FilePath $setup -ArgumentList "/S /D=$installTarget" -PassThru -Wait -WindowStyle Hidden
    if ($result.ExitCode -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $installTarget 'SHERLOG.exe'))) {
        throw 'Test install/update failed.'
    }
}
Write-Output "PASS: test installer $Action"
