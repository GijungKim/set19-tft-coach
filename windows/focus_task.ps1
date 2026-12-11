$ErrorActionPreference = 'Continue'
Remove-Item -LiteralPath 'A:\tft-training\poc\windows.txt' -Force -ErrorAction SilentlyContinue
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\focus_game.ps1'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\<windows-user>" -LogonType Interactive
Register-ScheduledTask -TaskName 'TftFocus' -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'TftFocus'
Start-Sleep -Seconds 6
Get-Content -LiteralPath 'A:\tft-training\poc\windows.txt' -ErrorAction SilentlyContinue
