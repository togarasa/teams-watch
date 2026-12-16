# Draws bell.ico (blue bell, sizes 16-256) for the "Teams watcher" desktop shortcut.
Add-Type -AssemblyName System.Drawing
$out = Join-Path $PSScriptRoot 'bell.ico'
$sizes = 16, 24, 32, 48, 64, 128, 256
$pngs = foreach ($n in $sizes) {
  $bmp = New-Object Drawing.Bitmap $n, $n
  $g = [Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = 'AntiAlias'; $g.Clear([Drawing.Color]::Transparent)
  $s = $n / 256.0
  $blue = New-Object Drawing.Drawing2D.LinearGradientBrush((New-Object Drawing.PointF(0, (20 * $s))), (New-Object Drawing.PointF(0, (230 * $s))),
          [Drawing.Color]::FromArgb(255, 70, 150, 255), [Drawing.Color]::FromArgb(255, 0, 70, 220))
  $dark = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(255, 0, 50, 170))
  # bell body: dome + flared skirt
  $p = New-Object Drawing.Drawing2D.GraphicsPath
  $p.AddArc([float](58 * $s), [float](34 * $s), [float](140 * $s), [float](140 * $s), 180, 180)
  $p.AddBezier([float](198 * $s), [float](104 * $s), [float](198 * $s), [float](160 * $s), [float](206 * $s), [float](178 * $s), [float](232 * $s), [float](196 * $s))
  $p.AddLine([float](232 * $s), [float](196 * $s), [float](24 * $s), [float](196 * $s))
  $p.AddBezier([float](24 * $s), [float](196 * $s), [float](50 * $s), [float](178 * $s), [float](58 * $s), [float](160 * $s), [float](58 * $s), [float](104 * $s))
  $p.CloseFigure()
  $g.FillPath($blue, $p)
  # rim, top knob, clapper
  $g.FillRectangle($dark, [float](20 * $s), [float](190 * $s), [float](216 * $s), [float](18 * $s))
  $g.FillEllipse($dark, [float](112 * $s), [float](12 * $s), [float](32 * $s), [float](32 * $s))
  $g.FillEllipse($dark, [float](100 * $s), [float](206 * $s), [float](56 * $s), [float](40 * $s))
  if ($n -ge 48) {  # shine
    $shine = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(90, 255, 255, 255))
    $g.FillEllipse($shine, [float](84 * $s), [float](62 * $s), [float](30 * $s), [float](80 * $s))
  }
  $g.Dispose()
  $ms = New-Object IO.MemoryStream; $bmp.Save($ms, [Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
  , $ms.ToArray()
}
# ICO container with PNG entries
$fs = [IO.File]::Create($out); $w = New-Object IO.BinaryWriter $fs
$w.Write([uint16]0); $w.Write([uint16]1); $w.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
  $d = if ($sizes[$i] -ge 256) { 0 } else { $sizes[$i] }
  $w.Write([byte]$d); $w.Write([byte]$d); $w.Write([byte]0); $w.Write([byte]0)
  $w.Write([uint16]1); $w.Write([uint16]32); $w.Write([uint32]$pngs[$i].Length); $w.Write([uint32]$offset)
  $offset += $pngs[$i].Length
}
foreach ($b in $pngs) { $w.Write($b) }
$w.Close()
"written $out"
