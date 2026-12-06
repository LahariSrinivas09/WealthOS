# WealthOS One-Command Local Execution Routine (Windows PowerShell)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RootDir

if (-not (Test-Path ".venv")) {
    Write-Host "[WealthOS] Creating Python virtual environment..."
    python -m venv .venv
}

Write-Host "[WealthOS] Installing/verifying Python dependencies..."
.\.venv\Scripts\pip.exe install -q -r requirements.txt

if (-not (Test-Path "frontend\node_modules")) {
    Write-Host "[WealthOS] Installing frontend npm dependencies..."
    Push-Location frontend
    npm ci
    Pop-Location
}

Write-Host "[WealthOS] Running 50-account 24-month sample simulation..."
.\.venv\Scripts\python.exe simulation\runner.py --seed 42 --months 24 --clients 50

Write-Host "[WealthOS] Starting FastAPI backend on http://127.0.0.1:8000 ..."
$backend = Start-Process -FilePath ".\.venv\Scripts\uvicorn.exe" -ArgumentList "backend.src.main:app --host 127.0.0.1 --port 8000" -PassThru

Write-Host "[WealthOS] Starting Vite React dashboard on http://localhost:5173 ..."
Push-Location frontend
try {
    npm run dev
} finally {
    Pop-Location
    if ($backend -and -not $backend.HasExited) {
        Stop-Process -Id $backend.Id -Force
    }
}
