# Registers a daily Windows scheduled task for the watcher (runs as the current user).
param([string]$At = '7:00am', [string]$TaskName = 'JobSignalWatcher', [switch]$NoReplace)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$python = (Get-Command pythonw.exe).Source
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$root\watcher.py`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $At
# Catch up after the machine was off or asleep at the scheduled time.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force:(-not $NoReplace)
