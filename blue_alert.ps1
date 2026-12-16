param(
  [string]$Label = 'Teams',          # written into the marker file
  [string]$MessageB64 = '',
  [int]$AutoOkAfterMs = 0,          # self-test only
  [double]$DarkenEveryMin = 3,      # the colour gets one step darker after each of these intervals
  [string]$ColorHex = '#005AFF',    # alert colour (from config.json / settings window)
  [string]$HeadB64 = '',            # headline, base64 utf8
  [switch]$NoBeep
)
# Full-screen flashing "new Teams message" alert of teams-watch (Windows), on every monitor.
# - A click anywhere (or Enter / Esc) closes this alert on all monitors.
# - Several alerts at once share the screens: each one registers in .\alerts\ and every alert re-tiles
#   itself into a grid slot every second, so all are visible side by side and the rest grow back when one closes.
# - Every $DarkenEveryMin minutes the blue gets darker, so an old alert looks older than a new one.
# Started by the watcher (teamswatch/infrastructure/windows.py); by hand, e.g. as a test:
#   powershell -STA -NoProfile -ExecutionPolicy Bypass -File .\blue_alert.ps1 -MessageB64 <base64 utf8> -AutoOkAfterMs 3000
$Message = if ($MessageB64) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($MessageB64)) } else { 'You have a new message in Microsoft Teams.' }
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$HeadText = if ($HeadB64) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($HeadB64)) } else { 'NEW TEAMS MESSAGE' }
$base = [System.Drawing.ColorTranslator]::FromHtml($ColorHex)
# Per-monitor DPI awareness, so Screen.Bounds are real pixels on both monitors (they use different scaling).
Add-Type -Namespace TeamsWatchAlert -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr v); [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);'
try { if (-not [TeamsWatchAlert.Dpi]::SetProcessDpiAwarenessContext([IntPtr](-4))) { [void][TeamsWatchAlert.Dpi]::SetProcessDPIAware() } } catch { try { [void][TeamsWatchAlert.Dpi]::SetProcessDPIAware() } catch {} }

$alertDir = Join-Path $PSScriptRoot 'alerts'
New-Item -ItemType Directory -Force -Path $alertDir | Out-Null
$startedAt = Get-Date
$myId = '{0:yyyyMMddHHmmssfff}_{1}' -f $startedAt, $PID
$myFile = Join-Path $alertDir "$myId.alert"
Set-Content -Path $myFile -Value $Label -Encoding utf8

function Get-LiveAlerts {
  # Alert ids in start order. Files of alerts whose process is gone (crash, kill) are cleaned up.
  $ids = New-Object System.Collections.ArrayList
  foreach ($fi in @(Get-ChildItem -Path $alertDir -Filter '*.alert' -ErrorAction SilentlyContinue | Sort-Object Name)) {
    $procId = 0; [void][int]::TryParse(($fi.BaseName -split '_')[-1], [ref]$procId)
    if ($procId -eq $PID -or ($procId -and (Get-Process -Id $procId -ErrorAction SilentlyContinue))) { [void]$ids.Add($fi.BaseName) }
    else { Remove-Item -LiteralPath $fi.FullName -ErrorAction SilentlyContinue }
  }
  if (-not $ids.Contains($myId)) { [void]$ids.Add($myId) }
  return , $ids
}

$views = New-Object System.Collections.ArrayList   # one entry per monitor: form + labels
$script:closing = $false
$script:lastLayout = ''
$script:tick = 0
$script:closeMe = {
  if ($script:closing) { return }; $script:closing = $true
  try { $script:timer.Stop() } catch {}
  Remove-Item -LiteralPath $myFile -ErrorAction SilentlyContinue
  foreach ($v in @($views)) { try { if (-not $v.Form.IsDisposed) { $v.Form.Hide(); $v.Form.Close() } } catch {} }
  [System.Windows.Forms.Application]::ExitThread()
}

function New-Label([string]$dock) {
  $l = New-Object System.Windows.Forms.Label
  $l.Dock = $dock; $l.TextAlign = 'MiddleCenter'; $l.BackColor = $base
  $l.ForeColor = [System.Drawing.Color]::White; $l.UseMnemonic = $false
  $l.Add_MouseDown({ & $script:closeMe })
  return $l
}

foreach ($screen in [System.Windows.Forms.Screen]::AllScreens) {
  $f = New-Object System.Windows.Forms.Form
  $f.Text = "Teams message"; $f.FormBorderStyle = 'None'; $f.TopMost = $true; $f.ShowInTaskbar = $true
  $f.StartPosition = 'Manual'; $f.Bounds = $screen.Bounds; $f.BackColor = $base
  $f.KeyPreview = $true; $f.Cursor = [System.Windows.Forms.Cursors]::Hand
  $msg = New-Label 'Fill';   $msg.Text = $Message
  $age = New-Label 'Bottom'
  $head = New-Label 'Top';   $head.Text = $HeadText   # not $Head: PowerShell names are case-insensitive, $head is the label
  $f.Controls.Add($msg); $f.Controls.Add($age); $f.Controls.Add($head)
  $f.Add_MouseDown({ & $script:closeMe })
  $f.Add_KeyDown({ param($s, $e) if ($e.KeyCode -eq 'Escape' -or $e.KeyCode -eq 'Enter' -or $e.KeyCode -eq 'Space') { & $script:closeMe } })
  $f.Add_FormClosed({ & $script:closeMe })
  [void]$views.Add([pscustomobject]@{ Form = $f; Screen = $screen; Head = $head; Msg = $msg; Age = $age })
}

function Set-AlertLayout {
  # Grid slot of this alert among all live alerts, the same slot on every monitor. The last row stretches to fill.
  $ids = Get-LiveAlerts
  $n = $ids.Count; $i = [Math]::Max(0, $ids.IndexOf($myId))
  $cols = [int][Math]::Ceiling([Math]::Sqrt($n)); $rows = [int][Math]::Ceiling($n / $cols)
  $row = [int][Math]::Floor($i / $cols); $col = $i % $cols
  $inRow = if ($row -eq $rows - 1) { $n - ($rows - 1) * $cols } else { $cols }
  $key = "$n/$i"
  if ($key -eq $script:lastLayout) { return }
  $script:lastLayout = $key
  foreach ($v in $views) {
    $b = $v.Screen.Bounds
    $w = [int][Math]::Floor($b.Width / $inRow); $h = [int][Math]::Floor($b.Height / $rows)
    $v.Form.Bounds = New-Object System.Drawing.Rectangle(($b.X + $col * $w), ($b.Y + $row * $h), $w, $h)
    $scale = [Math]::Min($h, $w * 0.6)
    $v.Head.Height = [int]($h * 0.32); $v.Age.Height = [int]($h * 0.18)
    $px = [System.Drawing.GraphicsUnit]::Pixel; $bold = [System.Drawing.FontStyle]::Bold
    $v.Head.Font = New-Object System.Drawing.Font('Segoe UI', [float][Math]::Max(22, [Math]::Min(150, $scale / 7)), $bold, $px)
    $v.Msg.Font  = New-Object System.Drawing.Font('Segoe UI', [float][Math]::Max(15, [Math]::Min(60, $scale / 18)), $bold, $px)
    $v.Age.Font  = New-Object System.Drawing.Font('Segoe UI', [float][Math]::Max(14, [Math]::Min(32, $scale / 30)), [System.Drawing.FontStyle]::Regular, $px)
  }
}

function Update-AlertLook {
  # Flash between a bright and a dim red; both get darker by one step every $DarkenEveryMin minutes (floor 15 %).
  $mins = ((Get-Date) - $startedAt).TotalMinutes
  $step = [int][Math]::Floor($mins / $DarkenEveryMin)
  $factor = [Math]::Max(0.15, [Math]::Pow(0.8, $step))
  $on = ($script:tick % 2) -eq 0
  $k = $factor * $(if ($on) { 1.0 } else { 0.45 })
  $color = [System.Drawing.Color]::FromArgb(255, [int]($base.R * $k), [int]($base.G * $k), [int]($base.B * $k))
  $ago = [int][Math]::Floor($mins)
  $ageText = "Arrived {0:HH:mm} ({1} min ago) - click anywhere to close" -f $startedAt, $ago
  foreach ($v in $views) {
    if ($v.Form.IsDisposed) { continue }
    $v.Form.SuspendLayout()
    $v.Form.BackColor = $color; $v.Head.BackColor = $color; $v.Msg.BackColor = $color; $v.Age.BackColor = $color   # solid, no transparent labels -> no dark box mid-flash
    if ($v.Age.Text -ne $ageText) { $v.Age.Text = $ageText }
    $v.Form.ResumeLayout()
  }
}

$script:timer = New-Object System.Windows.Forms.Timer; $script:timer.Interval = 500
$script:timer.Add_Tick({
  $script:tick++
  Update-AlertLook
  if ($script:tick % 2 -eq 0) {
    Set-AlertLayout                                                  # re-tile every second
    foreach ($v in $views) { if (-not $v.Form.IsDisposed) { [void][TeamsWatchAlert.Dpi]::SetWindowPos($v.Form.Handle, [IntPtr](-1), 0, 0, 0, 0, 0x13) } }   # stay above the taskbar (TOPMOST, no move/size/activate)
  }
  if (-not $NoBeep -and $script:tick -le 20 -and $script:tick % 4 -eq 1) { [Console]::Beep(880, 150) }   # a few beeps at the start only
})
Set-AlertLayout; Update-AlertLook
foreach ($v in $views) { $v.Form.Show() }; $views[0].Form.Activate()
$script:timer.Start()
if ($AutoOkAfterMs -gt 0) { $script:autoOk = New-Object System.Windows.Forms.Timer; $script:autoOk.Interval = $AutoOkAfterMs; $script:autoOk.Add_Tick({ $script:autoOk.Stop(); & $script:closeMe }); $script:autoOk.Start() }
try { [System.Windows.Forms.Application]::Run() } finally { Remove-Item -LiteralPath $myFile -ErrorAction SilentlyContinue }
