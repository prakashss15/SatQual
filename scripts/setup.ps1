# SatQual one-time setup (Windows PowerShell). Everything is installed INSIDE the project folder:
#   .venv\                Python packages
#   frontend\node_modules  Node packages
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-DemoData]
param([switch]$DemoData)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== Checking Python and Node.js ==" -ForegroundColor Cyan
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python 3.11+ was not found on PATH." }
python --version
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { throw "Node.js 18+ was not found on PATH." }
node --version

Write-Host "== Creating Python virtual environment (.venv) ==" -ForegroundColor Cyan
if (-not (Test-Path ".venv\Scripts\python.exe")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "== Installing frontend packages ==" -ForegroundColor Cyan
Push-Location frontend
npm install
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed" }
Pop-Location

Write-Host "== Creating folders and applying database migrations (data\satqual.db) ==" -ForegroundColor Cyan
foreach ($d in "data", "datasets\raw", "datasets\processed", "datasets\vibration", "results\calculations", "results\graphs", "results\reports") {
  New-Item -ItemType Directory -Force $d | Out-Null
}
Push-Location backend
..\.venv\Scripts\flask.exe --app "app:create_app(init_db=False)" db upgrade
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Database migration failed" }
Pop-Location

if ($DemoData) {
  Write-Host "== Generating demonstration datasets and campaigns ==" -ForegroundColor Cyan
  .\.venv\Scripts\python.exe scripts\generate_demo_data.py
  .\.venv\Scripts\python.exe scripts\run_demo_campaign.py
}
Write-Host "Setup complete. Start the app with:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1" -ForegroundColor Green
