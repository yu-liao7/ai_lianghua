param(
    [Parameter(Mandatory = $true)][string]$PythonPath,
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')][string]$At = '18:00',
    [string]$OutputDirectory = "",
    [ValidateSet('none', 'qfq', 'hfq')][string]$Adjustment = 'none'
)
$ErrorActionPreference = 'Stop'
$PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
if ($PythonPath.Contains('"') -or $OutputDirectory.Contains('"')) { throw 'Paths cannot contain double quotes' }
$projectRoot = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $PSScriptRoot 'run_daily_collection.ps1'
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $projectRoot 'data\daily' }
if ((Get-TimeZone).BaseUtcOffset.TotalHours -ne 8) {
    throw 'Set Windows time zone to China Standard Time first. The scheduled hour is local Windows time.'
}
$arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -PythonPath "{1}" -OutputDirectory "{2}" -Adjustment {3}' -f $runner, $PythonPath, $OutputDirectory, $Adjustment
$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument $arguments -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 20)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'QuantAgent-Daily-Ashare-CSV' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Collect current-day A-share daily CSV after market close' -Force | Out-Null
Write-Output "Installed QuantAgent-Daily-Ashare-CSV at $At (UTC+8). Keep this computer on and this user logged in. Output: $OutputDirectory"
