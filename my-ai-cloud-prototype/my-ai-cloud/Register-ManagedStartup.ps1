[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ManagementDirectory,
    [Parameter(Mandatory)][string]$PythonExecutable
)
$ErrorActionPreference = 'Stop'
$folder = (Resolve-Path -LiteralPath $ManagementDirectory).Path
$python = (Resolve-Path -LiteralPath $PythonExecutable).Path
$launcher = Join-Path $PSScriptRoot 'managed.py'
$name = 'FlashHook My AI Cloud Managed'
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw 'Task already exists; inspect it before changing anything.' }
if (!(Test-Path -LiteralPath (Join-Path $folder 'access.dpapi'))) { throw 'Run managed setup first.' }
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$cred = Get-Credential -UserName $account -Message 'Windows account password for Task Scheduler startup. Use the account that enrolled the PIN.'
if (!$cred -or $cred.UserName -ne $account) { throw 'Account mismatch or cancelled.' }
$action = New-ScheduledTaskAction -Execute $python -Argument ('"{0}" --home "{1}"' -f $launcher,$folder) -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
try {
    Register-ScheduledTask -TaskName $name -User $account -Password $cred.GetNetworkCredential().Password -RunLevel Limited -Action $action -Trigger $trigger -Settings $settings | Out-Null
} finally {
    Remove-Variable cred
}
Write-Output 'Startup task registered. Start it only after the previous coordinator has stopped.'
