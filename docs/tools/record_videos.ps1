# Records the user-guide videos (docs/media/*.webm) with playwright-cli and adds a seek index.
# Prerequisites: npm install (in this folder); a local server for the docs folder:
#   Start-Process python -ArgumentList '-m','http.server','8765','--bind','127.0.0.1','--directory','..'
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$ff = Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Recurse -Filter ffmpeg-win64.exe -ErrorAction SilentlyContinue |
      Select-Object -Last 1 -ExpandProperty FullName
if (-not $ff) { throw "Playwright's ffmpeg not found - run: npx playwright install ffmpeg" }
$media = (Resolve-Path ..\media).Path -replace '\\', '/'
$script = Join-Path $env:TEMP 'teamswatch_record_videos.js'
(Get-Content record_videos.js -Raw).Replace('__MEDIA__', "$media/") | Set-Content $script -Encoding utf8
npx playwright-cli open | Out-Null
npx playwright-cli run-code --filename=$script
foreach ($raw in Get-ChildItem ..\media -Filter *.raw.webm) {
  $out = $raw.FullName -replace '\.raw\.webm$', '.webm'
  & $ff -hide_banner -loglevel error -y -i $raw.FullName -c copy "$out.tmp.webm"   # remux: writes cues -> seekable
  if ($LASTEXITCODE -eq 0 -and (Test-Path "$out.tmp.webm") -and (Get-Item "$out.tmp.webm").Length -gt 0) {
    Move-Item -Force "$out.tmp.webm" $out
    Remove-Item $raw.FullName
    "ready $out"
  } else {
    Write-Warning "remux failed, kept $($raw.FullName)"
  }
}
