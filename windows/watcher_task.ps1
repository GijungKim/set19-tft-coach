$ErrorActionPreference = 'Continue'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\capture_watcher.ps1'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\<windows-user>" -LogonType Interactive
Register-ScheduledTask -TaskName 'TftCaptureWatcher' -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'TftCaptureWatcher'
Start-Sleep -Seconds 3
Get-ScheduledTaskInfo -TaskName 'TftCaptureWatcher' | Select-Object LastRunTime, LastTaskResult
