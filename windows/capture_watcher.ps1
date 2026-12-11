$ErrorActionPreference = 'Continue'
$request = 'A:\tft-training\poc\capture-request'
while ($true) {
  if (Test-Path -LiteralPath $request) {
    Remove-Item -LiteralPath $request -Force -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName 'TftCapture' -ErrorAction SilentlyContinue
  }
  Start-Sleep -Seconds 2
}
