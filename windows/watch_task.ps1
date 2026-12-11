$ErrorActionPreference = 'Continue'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\run_watch.ps1'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\<windows-user>" -LogonType Interactive
Register-ScheduledTask -TaskName 'TftWatch' -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'TftWatch'
Start-Sleep -Seconds 5
Get-ScheduledTask -TaskName 'TftWatch' | Select-Object TaskName, State
Get-ScheduledTaskInfo -TaskName 'TftWatch' | Select-Object LastRunTime, LastTaskResult
