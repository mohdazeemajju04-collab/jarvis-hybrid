# Hybrid Jarvis one-click setup script for Windows
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Hybrid Jarvis Setup ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    Write-Host "Creating Python virtual environment (.venv)..."
    python -m venv --system-site-packages .venv
}

$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install -r requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example — paste your GEMINI_API_KEY in .env when ready." -ForegroundColor Yellow
}

Write-Host "`nSetup complete!" -ForegroundColor Green
Write-Host "  Dashboard : scripts\start_jarvis.bat"
Write-Host "  CLI Mode  : scripts\start_cli.bat"
Write-Host "  Offline AI: scripts\install_ollama.ps1 (optional)"
