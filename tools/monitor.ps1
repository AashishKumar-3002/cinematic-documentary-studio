param(
    [ValidateSet('install','run','status','remove')][string]$Command = 'status',
    [ValidateRange(1,24)][int]$IntervalHours = 2
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/env.ps1"
$taskPython = Join-Path $studioRoot '.venv/Scripts/python.exe'
if (-not (Test-Path $taskPython)) {
    $taskPython = (Get-Command python -ErrorAction Stop).Source
}
$scriptPath = Join-Path $PSScriptRoot 'topic_monitor.py'
$taskKey = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($studioRoot)).Replace('/','_').Replace('+','-').TrimEnd('=')
$taskName = "ContentStudio-Monitor-$taskKey"
$configPath = Join-Path $studioRoot '.cache/monitor/config.json'
switch ($Command) {
    'install' {
        if (-not (Test-Path $configPath)) {
            & $taskPython $scriptPath init
            if ($LASTEXITCODE -ne 0) { throw 'Monitor initialization failed' }
        }
        $config = Get-Content -Raw $configPath | ConvertFrom-Json
        $remaining = [DateTimeOffset]::Parse($config.expires_at) - [DateTimeOffset]::Now
        if ($remaining.TotalSeconds -le 60) { throw 'Watch expired. Extend expires_at in the config before installing.' }
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Command run" -WorkingDirectory $studioRoot
        $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Hours $IntervalHours) -RepetitionDuration $remaining
        $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
        Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        Write-Output "Installed $taskName every $IntervalHours hours through $($config.expires_at)"
    }
    'run' {
        & $taskPython $scriptPath run
        exit $LASTEXITCODE
    }
    'status' {
        Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Select-Object TaskName,State
        if (Test-Path $configPath) { & $taskPython $scriptPath status }
    }
    'remove' {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Output 'Schedule removed. Research remains in .cache/monitor.'
    }
}
