<#
.SYNOPSIS
  يوقف Ollama وخدمات المشروع بعد العرض. البيانات تبقى (بدون -v).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-stop.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-stop.ps1 -KeepServices
#>
param([switch]$KeepServices)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host '==> Ollama' -ForegroundColor Cyan
$procs = @(Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue)
if ($procs.Count -eq 0) {
    Write-Host '    Ollama مو شغّال'
} else {
    $procs | Stop-Process -Force
    Write-Host "    OK  وقّفنا $($procs.Count) عملية Ollama (والنموذج طلع من الذاكرة)" -ForegroundColor Green
}

if (-not $KeepServices) {
    Write-Host '==> docker compose down (بدون -v: البيانات تبقى)' -ForegroundColor Cyan
    docker compose down
    if ($LASTEXITCODE -eq 0) { Write-Host '    OK  الخدمات وقفت' -ForegroundColor Green }
}

Write-Host "`nخلصنا. عشان تشغّل كل شي مرة ثانية: .\scripts\demo-start.ps1"
