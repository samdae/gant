[CmdletBinding()]
param(
    [string]$Pythonw = (Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'TradingAgents-ForecastLab\.venv\Scripts\pythonw.exe'),
    [string]$DataRoot = (Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'TradingAgents-research-data\mer-blog'),
    [ValidateSet('S4U', 'Interactive')][string]$LogonType = 'Interactive'
)
$ErrorActionPreference = 'Stop'
$python = (Resolve-Path -LiteralPath $Pythonw).Path
$collector = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'collect-column-insight.py')).Path
if ([IO.Path]::GetFileName($python) -ne 'pythonw.exe') { throw 'Use windowless pythonw.exe.' }
$root = [IO.Path]::GetFullPath($DataRoot)
$taskName = 'TradingAgents Column Insight Daily'
$action = New-ScheduledTaskAction -Execute $python -Argument ('-B "{0}" --root "{1}"' -f $collector, $root) -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Daily -At '08:30'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30) -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType $LogonType -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Archive public Column Insight source posts to the native Windows file store.' -Force | Select-Object TaskName,State
