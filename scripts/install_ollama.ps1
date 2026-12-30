# Optional helper to install Ollama and a starter offline model on Windows
param(
    [string]$Model = "qwen2.5:7b"
)

$ErrorActionPreference = "Stop"
Write-Host "=== Offline Ollama Setup for Jarvis ===" -ForegroundColor Cyan

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Ollama via winget..."
    winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
} else {
    Write-Host "Ollama is already installed." -ForegroundColor Green
}

Write-Host "`nPulling offline model: $Model (this downloads a few GB once)..."
ollama pull $Model

Write-Host "`nDone! Make sure OLLAMA_MODEL=$Model is set in .env." -ForegroundColor Green
