# Creates Windows Desktop and Start Menu shortcuts for Hybrid Jarvis
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Shell = New-Object -ComObject WScript.Shell

$Desktop = [Environment]::GetFolderPath("Desktop")
if ([string]::IsNullOrWhiteSpace($Desktop)) {
    $Desktop = Join-Path $env:USERPROFILE "Desktop"
}

$Programs = [Environment]::GetFolderPath("Programs")
if ([string]::IsNullOrWhiteSpace($Programs)) {
    $Programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
}

$StartMenu = Join-Path $Programs "JARVIS Hybrid"
$HudBat = Join-Path $ProjectRoot "scripts\start_jarvis.bat"
$CliBat = Join-Path $ProjectRoot "scripts\start_cli.bat"

function New-JarvisShortcut([string]$Path, [string]$Target, [string]$Description) {
    $parent = Split-Path -Parent $Path
    if (-not (Test-Path $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $sc = $Shell.CreateShortcut($Path)
    $sc.TargetPath = $Target
    $sc.WorkingDirectory = $ProjectRoot
    $sc.Description = $Description
    $sc.Save()
    Write-Host "Created: $Path"
}

New-JarvisShortcut (Join-Path $Desktop "JARVIS Hybrid.lnk") $HudBat "Launch Hybrid Jarvis HUD Dashboard"
New-JarvisShortcut (Join-Path $StartMenu "JARVIS Hybrid HUD.lnk") $HudBat "Launch Hybrid Jarvis HUD Dashboard"
New-JarvisShortcut (Join-Path $StartMenu "JARVIS Hybrid CLI.lnk") $CliBat "Launch Hybrid Jarvis Terminal CLI"
