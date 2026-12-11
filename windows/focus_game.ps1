$ErrorActionPreference = 'Continue'
$log = 'A:\tft-training\poc\windows.txt'
$lines = New-Object System.Collections.Generic.List[string]
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class Win32Focus { [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow); [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd); [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd); [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd); }'
$procs = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 }
foreach ($p in $procs) {
  $lines.Add("$($p.ProcessName)|$($p.Id)|$($p.MainWindowTitle)|$($p.MainWindowHandle)")
}
$target = $procs | Where-Object { $_.ProcessName -like 'TFTClient*' -or $_.MainWindowTitle -match 'Teamfight Tactics' } | Select-Object -First 1
if ($target) {
  $hwnd = $target.MainWindowHandle
  if ([Win32Focus]::IsIconic($hwnd)) { [Win32Focus]::ShowWindow($hwnd, 9) | Out-Null }
  Start-Sleep -Milliseconds 300
  [Win32Focus]::ShowWindow($hwnd, 3) | Out-Null
  [Win32Focus]::BringWindowToTop($hwnd) | Out-Null
  [Win32Focus]::SetForegroundWindow($hwnd) | Out-Null
  $lines.Add("FOCUSED|$($target.ProcessName)|$($target.MainWindowTitle)|$hwnd")
} else {
  $lines.Add('FOCUSED|none found')
}
$lines | Set-Content -LiteralPath $log -Encoding ASCII
