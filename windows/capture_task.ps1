$ErrorActionPreference = 'Continue'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -File C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\capture.ps1'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\<windows-user>" -LogonType Interactive
Register-ScheduledTask -TaskName 'TftCapture' -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'TftCapture'
Start-Sleep -Seconds 8
Get-Item -LiteralPath 'C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\capture.png' | Select-Object Length, LastWriteTime
Get-ScheduledTaskInfo -TaskName 'TftCapture' | Select-Object LastRunTime, LastTaskResult
