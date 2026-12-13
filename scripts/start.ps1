# Start SatQual: Flask backend (http://127.0.0.1:5000) + React/Vite frontend (http://localhost:5173).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) { throw "Run scripts\setup.ps1 first (.venv missing)." }
if (-not (Test-Path "frontend\node_modules")) { throw "Run scripts\setup.ps1 first (frontend\node_modules missing)." }

Write-Host "Starting Flask backend on http://127.0.0.1:5000 ..." -ForegroundColor Cyan
$backend = Start-Process -FilePath "$Root\.venv\Scripts\python.exe" -ArgumentList "run.py" `
  -WorkingDirectory "$Root\backend" -PassThru -NoNewWindow

Start-Sleep -Seconds 4
if ($backend.HasExited) { throw "Backend failed to start (exit code $($backend.ExitCode)). Check the messages above." }
try {
  $h = Invoke-RestMethod -Uri "http://127.0.0.1:5000/api/health" -TimeoutSec 10
  Write-Host "Backend OK - database: $($h.data.database)" -ForegroundColor Green
} catch { Write-Warning "Backend is starting slowly; the frontend will retry." }

Write-Host "Starting React frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Write-Host "Open http://localhost:5173 in your browser. Press Ctrl+C to stop the frontend; the backend stops with this window." -ForegroundColor Green
try {
  Push-Location frontend
  npm run dev
} finally {
  Pop-Location
  if (-not $backend.HasExited) { Stop-Process -Id $backend.Id -Force }
}
