# Runs all tests (incl. architecture tests) with branch coverage; fails below 80 %.
# Needs the .venv once: python -m venv .venv; .venv\Scripts\pip install pytest coverage
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $py -m coverage erase
& $py -m coverage run --branch --source=teamswatch -m pytest tests -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py -m coverage report -m --fail-under=80
$rc = $LASTEXITCODE
& $py -m coverage html -d coverage_html | Out-Null
"HTML report: $PSScriptRoot\coverage_html\index.html"
exit $rc
