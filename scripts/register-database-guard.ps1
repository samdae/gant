#requires -Version 5.1
[CmdletBinding()]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$taskName = 'TradingAgents Database Guard'
$description = 'GANT PostgreSQL process monitor (ForecastLab and V3). Stop this task for database maintenance.'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\pythonw.exe'
$guard = Join-Path $PSScriptRoot 'database-guard.py'
$arguments = '-I -S "{0}"' -f $guard
if ($project -notmatch '^[A-Za-z]:\\' -or $project.Contains('%')) {
    throw 'The guard requires an absolute local Windows project path.'
}
foreach ($file in @($python, $guard)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "Guard prerequisite not found: $file"
    }
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-ScheduledTaskPrincipal -UserId $identity.User.Value -LogonType Interactive -RunLevel Limited
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $project
$options = @{
    Hidden = $true
    MultipleInstances = 'IgnoreNew'
    ExecutionTimeLimit = [TimeSpan]::Zero
    RestartInterval = New-TimeSpan -Minutes 1
    RestartCount = 999
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
}
$settings = New-ScheduledTaskSettingsSet @options
$definition = New-ScheduledTask -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description $description

function Test-GuardIdentity([string]$Account) {
    # Scheduler can return a SID, a short user name, or DOMAIN\user.
    if (-not $Account) { return $false }
    if ($Account -eq $identity.User.Value -or $Account -eq $identity.Name) { return $true }
    $name = [Security.Principal.NTAccount]::new($Account)
    return $name.Translate([Security.Principal.SecurityIdentifier]).Value -eq $identity.User.Value
}

function Get-GuardRegistration {
    # Enumerate just the root so a failed scheduler read is not treated as absence.
    $task = Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $taskName }
    if (-not $task) { return }
    $run = $task.Actions[0]
    $onLogon = $task.Triggers[0]
    $config = $task.Settings
    if ($task.Description -ne $description -or
        $task.Actions.Count -ne 1 -or $run.CimClass.CimClassName -ne 'MSFT_TaskExecAction' -or
        $run.Execute -ne $python -or $run.Arguments -cne $arguments -or $run.WorkingDirectory -ne $project -or
        $task.Triggers.Count -ne 1 -or $onLogon.CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger' -or
        -not $onLogon.Enabled -or $onLogon.Repetition.Interval -or $onLogon.EndBoundary -or
        -not (Test-GuardIdentity $onLogon.UserId) -or -not (Test-GuardIdentity $task.Principal.UserId) -or
        $task.Principal.LogonType -ne 'Interactive' -or $task.Principal.RunLevel -ne 'Limited' -or
        -not $config.Enabled -or -not $config.Hidden -or -not $config.AllowDemandStart -or
        -not $config.AllowHardTerminate -or $config.DisallowStartIfOnBatteries -or $config.StopIfGoingOnBatteries -or
        $config.RunOnlyIfIdle -or $config.RunOnlyIfNetworkAvailable -or $config.MultipleInstances -ne 'IgnoreNew' -or
        $config.ExecutionTimeLimit -ne 'PT0S' -or $config.RestartInterval -ne 'PT1M' -or
        $config.RestartCount -ne $options.RestartCount) {
        throw 'Guard task name collision or unexpected configuration. No task will be replaced.'
    }
    return $task
}

$task = Get-GuardRegistration
if (-not $CheckOnly) {
    if (-not $task) {
        # Never force an update of a task created concurrently.
        Register-ScheduledTask -TaskName $taskName -TaskPath '\' -InputObject $definition | Out-Null
        $task = Get-GuardRegistration
        if (-not $task) { throw 'Guard registration could not be verified.' }
    }
    if ($task.State -eq 'Ready') {
        Start-ScheduledTask -TaskPath '\' -TaskName $taskName
    }
    # A pythonw import error can end a process just after the start request returns.
    $stable = 0
    for ($i = 0; $i -lt 15 -and $stable -lt 4; $i++) {
        Start-Sleep -Seconds 1
        $task = Get-ScheduledTask -TaskPath '\' -TaskName $taskName
        if ($task.State -eq 'Running') { $stable++ } else { $stable = 0 }
    }
    if ($stable -lt 4) {
        throw 'Guard did not stay running. Inspect Get-ScheduledTaskInfo and the guard log.'
    }
}

[ordered]@{
    task = $taskName
    checkOnly = [bool]$CheckOnly
    state = if ($task) { [string]$task.State } else { 'Missing' }
    execute = $action.Execute
    arguments = $action.Arguments
    workingDirectory = $action.WorkingDirectory
    trigger = $trigger.CimClass.CimClassName
    logon = [string]$principal.LogonType
    runLevel = [string]$principal.RunLevel
    hidden = $settings.Hidden
    multipleInstances = [string]$settings.MultipleInstances
    executionTimeLimit = $settings.ExecutionTimeLimit
    restartInterval = $settings.RestartInterval
    restartCount = $settings.RestartCount
    allowOnBattery = -not ($settings.DisallowStartIfOnBatteries -or $settings.StopIfGoingOnBatteries)
} | ConvertTo-Json -Compress
