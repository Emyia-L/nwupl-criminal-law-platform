# One-click rollback to UI v1 (before consumer-grade visual redesign)
$ErrorActionPreference = 'Stop'
$src = Join-Path $PSScriptRoot '..\var\ui-backup-v1\src'
$dst = Join-Path $PSScriptRoot '..\apps\web\src'
if (-not (Test-Path $src)) {
    throw "Backup directory not found: $src"
}
Copy-Item "$src\main.tsx", "$src\App.tsx", "$src\styles.css" "$dst\" -Force
Copy-Item "$src\pages\*.css" "$dst\pages\" -Force
Copy-Item "$src\components\*.css" "$dst\components\" -Force
Write-Host "UI v1 restored to apps/web/src. Run 'npm.cmd --prefix apps/web run build' to rebuild."
