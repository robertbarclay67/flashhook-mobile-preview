$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCommand) {
    & $pythonCommand.Source "$PSScriptRoot\bridge.py"
    exit $LASTEXITCODE
}
$launcherCommand = Get-Command py -ErrorAction SilentlyContinue
if ($launcherCommand) {
    & $launcherCommand.Source -3 "$PSScriptRoot\bridge.py"
    exit $LASTEXITCODE
}
Write-Host 'Python 3.11 or newer is required. Install Python, then launch again.'
exit 1
