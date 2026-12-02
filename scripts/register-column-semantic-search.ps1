[CmdletBinding()]
param(
    [string]$Pythonw = (Join-Path $env:LOCALAPPDATA 'TradingAgentsV4\column-semantic-python\Scripts\pythonw.exe'),
    [string]$Archive = (Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'TradingAgents-research-data\mer-blog\archive'),
    [switch]$StartNow
)
$ErrorActionPreference = 'Stop'
$exe = (Resolve-Path -LiteralPath $Pythonw).Path
$script = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'column_semantic_search.py')).Path
$data = (Resolve-Path -LiteralPath $Archive).Path
if ([IO.Path]::GetFileName($exe) -ne 'pythonw.exe') { throw 'A windowless Python interpreter is required.' }
$name = 'TradingAgents Column Semantic Search'
$existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -notlike ('*"{0}"*' -f $script))) {
    throw 'A task with this name has an unrelated action.'
}
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$argsLine = '-B "{0}" --archive "{1}" --port 18743' -f $script, $data
$action = New-ScheduledTaskAction -Execute $exe -Argument $argsLine -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Serve the local multilingual E5 column evidence index to the GANT public viewer.' -Force | Out-Null
if ($StartNow) { Start-ScheduledTask -TaskName $name }
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
