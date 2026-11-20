param(
    [Parameter(Mandatory = $true)][string]$PythonPath,
    [string]$OutputDirectory = "",
    [ValidateSet('none', 'qfq', 'hfq')][string]$Adjustment = 'none'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) { throw "Python executable not found: $PythonPath" }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $projectRoot 'data\daily' }
$logDirectory = Join-Path $projectRoot 'data\logs'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$logPath = Join-Path $logDirectory ("daily_{0}.log" -f (Get-Date -Format 'yyyy-MM-dd_HHmmss'))
Set-Location -LiteralPath $projectRoot
# Conda's SSL libraries must be discoverable in a scheduler-created process.
$pythonDirectory = Split-Path -Parent $PythonPath
$env:PATH = "$pythonDirectory;$pythonDirectory\Library\bin;$pythonDirectory\DLLs;$pythonDirectory\Scripts;$env:PATH"
$env:PYTHONIOENCODING = 'utf-8'
& $PythonPath -u -m quant_agent.market.daily_collection --output $OutputDirectory --adjustment $Adjustment *> $logPath
exit $LASTEXITCODE
