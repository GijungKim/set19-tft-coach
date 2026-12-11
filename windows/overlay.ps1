$ErrorActionPreference = 'Continue'
Add-Content -LiteralPath 'C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\overlay.log' -Value ("start " + (Get-Date -Format o))
Add-Type -AssemblyName PresentationFramework
$PlanPath = 'A:\tft-training\poc\live-plan.json'

function Clean([string]$s) { return (($s -replace '\s*\d+g$', '').Trim()) }
function Brush($hex) {
  $c = [System.Windows.Media.Color]::FromArgb(238, [Convert]::ToInt32($hex.Substring(1, 2), 16), [Convert]::ToInt32($hex.Substring(3, 2), 16), [Convert]::ToInt32($hex.Substring(5, 2), 16))
  return New-Object System.Windows.Media.SolidColorBrush $c
}
function Join-Clean($items) {
  if (-not $items -or @($items).Count -eq 0) { return '-' }
  return (@($items) | ForEach-Object { Clean $_ }) -join ' | '
}

$win = New-Object System.Windows.Window
$win.Title = 'TFT Coach'
$win.Width = 392
$win.Height = 660
$win.WindowStyle = 'SingleBorderWindow'
$win.AllowsTransparency = $false
$win.Topmost = $false
$win.ResizeMode = 'NoResize'
$win.Left = 1150
$win.Top = 18

$border = New-Object System.Windows.Controls.Border
$border.CornerRadius = New-Object System.Windows.CornerRadius 18
$border.Background = Brush '#101424'
$border.Padding = New-Object System.Windows.Thickness 18
$panel = New-Object System.Windows.Controls.StackPanel
$border.Child = $panel
$win.Content = $border

function New-Label($text, $size, $colorHex, $bold) {
  $l = New-Object System.Windows.Controls.TextBlock
  $l.Text = $text
  $l.FontSize = $size
  if ($bold) { $l.FontWeight = 'Bold' }
  $l.Foreground = Brush $colorHex
  $l.TextWrapping = 'Wrap'
  return $l
}
function Add-Section([string]$name) {
  $label = New-Label $name.ToUpper() 11 '#8fa3c8' $true
  $label.Margin = New-Object System.Windows.Thickness 0, 10, 0, 4
  $panel.Children.Add($label) | Out-Null
  $val = New-Label '-' 14 '#e8ecf6' $false
  $panel.Children.Add($val) | Out-Null
  return $val
}

$title = New-Label 'TFT COACH' 16 '#e8ecf6' $true
$panel.Children.Add($title) | Out-Null
$sub = New-Label '' 12 '#9fb0d0' $false
$panel.Children.Add($sub) | Out-Null

$chipBorder = New-Object System.Windows.Controls.Border
$chipBorder.CornerRadius = New-Object System.Windows.CornerRadius 999
$chipBorder.HorizontalAlignment = 'Left'
$chipBorder.Margin = New-Object System.Windows.Thickness 0, 10, 0, 2
$chipBorder.Padding = New-Object System.Windows.Thickness 12, 5, 12, 5
$chipText = New-Object System.Windows.Controls.TextBlock
$chipText.FontWeight = 'Bold'
$chipText.Foreground = Brush '#0b0f1d'
$chipBorder.Child = $chipText
$chipBorder.Background = Brush '#888888'
$panel.Children.Add($chipBorder) | Out-Null

$buyVal = Add-Section 'Buy (rules)'
$sellVal = Add-Section 'Sell (rules)'
$shopVal = Add-Section 'Shop (OCR)'
$notesVal = Add-Section 'Notes'
$modelVal = Add-Section 'Model draft (unverified)'

$thinkBlock = New-Label '' 12 '#9fb0d0' $false
$thinkBlock.FontStyle = 'Italic'
$thinkBlock.Margin = New-Object System.Windows.Thickness 0, 14, 0, 8
$panel.Children.Add($thinkBlock) | Out-Null

$close = New-Object System.Windows.Controls.Button
$close.Content = 'Close'
$close.HorizontalAlignment = 'Left'
$close.Background = Brush '#1c2438'
$close.Foreground = Brush '#e8ecf6'
$close.Add_Click({ $win.Close() })
$panel.Children.Add($close) | Out-Null

$accentMap = @{ SAVE = '#3fb970'; LEVEL = '#4ea1ff'; ROLL = '#e8a33d'; BUY = '#b06ee8' }
function Update-Panel {
  try {
    $record = Get-Content -LiteralPath $PlanPath -Raw -Encoding UTF8 | ConvertFrom-Json
  }
  catch { return }
  $plan = $record.plan
  $meta = $record.meta
  if ($meta -and $meta.round) { $title.Text = "TFT COACH - ROUND $($meta.round)" }
  elseif ($meta -and $meta.status) { $title.Text = 'TFT COACH - WAITING' }
  $parts = @()
  if ($meta) {
    if ($null -ne $meta.level) { $parts += "Level $($meta.level)" }
    if ($null -ne $meta.gold) { $parts += "$($meta.gold) gold" }
    if ($meta.xp) { $parts += "XP $($meta.xp)" }
    if ($meta.updated) { $parts += "updated $($meta.updated)" }
    if ($meta.status) { $parts += $meta.status }
  }
  $sub.Text = ($parts -join ' | ')
  $action = '?'
  if ($plan -and $plan.action) { $action = $plan.action.ToUpper() }
  $chipText.Text = $action
  $accent = $accentMap[$action]
  if (-not $accent) { $accent = '#888888' }
  $chipBorder.Background = Brush $accent
  if ($plan) {
    $buyVal.Text = Join-Clean $plan.buy
    $sellVal.Text = Join-Clean $plan.sell
  }
  if ($meta -and $meta.shop) { $shopVal.Text = Join-Clean $meta.shop } else { $shopVal.Text = '-' }
  if ($record.notes) { $notesVal.Text = (@($record.notes) -join "`n") } else { $notesVal.Text = '-' }
  $model = $record.model
  if ($model) {
    $mlines = @()
    if ($model.action) { $mlines += ("action: " + $model.action) }
    if ($model.buy) { $mlines += ("buy: " + (Join-Clean $model.buy)) }
    if ($model.carry) { $mlines += ("carry: " + (Clean $model.carry)) }
    if ($model.in) { $mlines += ("in: " + (Join-Clean $model.in)) }
    if ($model.sell) { $mlines += ("sell: " + (Join-Clean $model.sell)) }
    $modelVal.Text = if ($mlines.Count -gt 0) { $mlines -join "`n" } else { '-' }
  } else { $modelVal.Text = '-' }
  if ($record.think) { $thinkBlock.Text = '"' + $record.think + '"' } else { $thinkBlock.Text = '' }
}
try { Update-Panel } catch { Add-Content -LiteralPath 'C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\overlay.log' -Value ("update err: " + $_.Exception.Message) }
$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromSeconds(5)
$timer.Add_Tick({ try { Update-Panel } catch { Add-Content -LiteralPath 'C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\overlay.log' -Value ("tick err: " + $_.Exception.Message) } })
$timer.Start()
$win.Show()
Add-Content -LiteralPath 'C:\Users\<windows-user>\AppData\Local\Temp\tft-probe\overlay.log' -Value ("shown left=" + $win.Left + " top=" + $win.Top)
[System.Windows.Threading.Dispatcher]::Run()
