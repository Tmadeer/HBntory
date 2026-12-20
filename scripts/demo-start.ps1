<#
.SYNOPSIS
  يجهّز كل شي للعرض: Docker Desktop، والخدمات الست، والنموذج حسب LLM_PROVIDER في .env،
  وسؤال تسخين واحد للتأكد إن النموذج يرد.

.DESCRIPTION
  - LLM_PROVIDER=groq (الأساسي): ما يشغّل Ollama. يتأكد إن المفتاح موجود وإن النموذج متاح
    (فحص الصحة ما يرسل سؤال)، ثم يرسل سؤالاً واحداً فقط للتأكد إن المفتاح يشتغل.
  - LLM_PROVIDER=ollama (الاحتياط): يشغّل Ollama ويسخّنه بسؤال (حتى دقيقتين أول مرة).
  - -UseOllama: تبديل طوارئ. يغيّر .env إلى ollama، ويعيد تشغيل ai_service، ويشغّل Ollama.
  - -UseGroq: يرجع لـGroq بعد الطوارئ.
  - -NoWarmup (أو -SkipWarmup): ما يرسل أي سؤال للنموذج.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-start.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-start.ps1 -UseOllama

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-start.ps1 -NoWarmup
#>
param(
    [Alias('NoWarmup')][switch]$SkipWarmup,
    [switch]$UseOllama,
    [switch]$UseGroq,
    [int]$DockerTimeoutSec = 240,
    [int]$HealthTimeoutSec = 240
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$envFile = Join-Path $root '.env'

function Write-Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Write-Ok($text)   { Write-Host "    OK  $text" -ForegroundColor Green }
function Write-Warn($text) { Write-Host "    !!  $text" -ForegroundColor Yellow }
function Fail($text)       { Write-Host "    FAIL  $text" -ForegroundColor Red; exit 1 }

function Test-Docker {
    docker info --format '{{.ServerVersion}}' *> $null
    return ($LASTEXITCODE -eq 0)
}

function Test-Url($url, $timeoutSec = 3) {
    try { Invoke-RestMethod -Uri $url -TimeoutSec $timeoutSec | Out-Null; return $true } catch { return $false }
}

# Read one value from .env (never printed for secrets).
function Get-EnvValue($key, $default = '') {
    foreach ($line in [IO.File]::ReadAllLines($envFile)) {
        if ($line -match "^\s*$key\s*=(.*)$") { return $Matches[1].Trim() }
    }
    return $default
}

# Change one value in .env, keeping the rest of the file as it is (UTF-8 without BOM).
function Set-EnvValue($key, $value) {
    $lines = [Collections.Generic.List[string]]([IO.File]::ReadAllLines($envFile))
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*$key\s*=") { $lines[$i] = "$key=$value"; $found = $true }
    }
    if (-not $found) { $lines.Add("$key=$value") }
    [IO.File]::WriteAllLines($envFile, $lines, [Text.UTF8Encoding]::new($false))
}

function Start-Ollama {
    $ollamaUrl = 'http://localhost:11434/api/version'
    if (Test-Url $ollamaUrl) { Write-Ok 'Ollama شغّال من قبل'; return }
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama -and (Test-Path 'D:\Apps\Ollama\ollama.exe')) { $ollama = 'D:\Apps\Ollama\ollama.exe' }
    if (-not $ollama) { Fail 'ما لقيت ollama.exe. ثبّته: winget install -e --id Ollama.Ollama' }
    if (-not $env:OLLAMA_MODELS) {
        $userModels = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User')
        if ($userModels) { $env:OLLAMA_MODELS = $userModels }
        elseif (Test-Path 'D:\ollama\models') { $env:OLLAMA_MODELS = 'D:\ollama\models' }
    }
    # نافذة مصغّرة خاصة بالخادم، يقفلها demo-stop.ps1
    Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Minimized
    $deadline = (Get-Date).AddSeconds(60)
    while (-not (Test-Url $ollamaUrl)) {
        if ((Get-Date) -gt $deadline) { Fail 'Ollama ما اشتغل خلال 60 ثانية. جرّب: ollama serve' }
        Start-Sleep -Seconds 2
    }
    Write-Ok "Ollama شغّال ($ollama)"
}

if ($UseOllama -and $UseGroq) { Fail 'اختر واحد بس: -UseOllama أو -UseGroq' }
if (-not (Test-Path $envFile)) { Fail 'ملف .env غير موجود. انسخه: Copy-Item .env.example .env' }

# 1. Docker Desktop -----------------------------------------------------------
Write-Step 'Docker Desktop'
if (-not (Test-Docker)) {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
        "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
    )
    $exe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $exe) { Fail 'ما لقيت Docker Desktop. شغّله يدوياً وأعد تشغيل السكربت.' }
    Write-Host "    تشغيل $exe"
    Start-Process -FilePath $exe
    $deadline = (Get-Date).AddSeconds($DockerTimeoutSec)
    while (-not (Test-Docker)) {
        if ((Get-Date) -gt $deadline) { Fail "Docker ما جهز خلال $DockerTimeoutSec ثانية." }
        Start-Sleep -Seconds 5
        Write-Host '    ...ننتظر Docker'
    }
}
Write-Ok "Docker $(docker info --format '{{.ServerVersion}}')"

# 2. المزوّد: من .env، أو تبديل بـ -UseOllama / -UseGroq -----------------------
Write-Step 'مزوّد النموذج'
if ($UseOllama) { Set-EnvValue 'LLM_PROVIDER' 'ollama'; Write-Warn 'تبديل طوارئ: LLM_PROVIDER=ollama في .env' }
if ($UseGroq)   { Set-EnvValue 'LLM_PROVIDER' 'groq';   Write-Ok 'رجوع: LLM_PROVIDER=groq في .env' }
$provider = (Get-EnvValue 'LLM_PROVIDER' 'ollama').ToLower()
if ($provider -notin @('groq', 'ollama', 'anthropic')) { Fail "قيمة LLM_PROVIDER غير معروفة: $provider" }
if ($provider -eq 'groq' -and -not (Get-EnvValue 'GROQ_API_KEY')) {
    Fail 'GROQ_API_KEY فاضي في .env. حطه، أو شغّل السكربت مع -UseOllama.'
}
Write-Ok "المزوّد: $provider"

# 3. الخدمات (يعيد إنشاء ai_service تلقائياً لو تغيّر المزوّد) ----------------
Write-Step 'docker compose up -d'
docker compose up -d
if ($LASTEXITCODE -ne 0) { Fail 'docker compose up فشل. شوف: docker compose logs' }

# 4. Ollama: فقط لو هو المزوّد ------------------------------------------------
if ($provider -eq 'ollama') {
    Write-Step 'Ollama'
    Start-Ollama
} else {
    Write-Ok "ما نحتاج Ollama الحين (المزوّد $provider). وقت الطوارئ: demo-start.ps1 -UseOllama"
}

# 5. كل الخدمات healthy -------------------------------------------------------
Write-Step 'ننتظر الخدمات الست تصير healthy'
$expected = 6
$deadline = (Get-Date).AddSeconds($HealthTimeoutSec)
while ($true) {
    $rows = docker compose ps --format '{{.Service}} {{.Health}}'
    $healthy = @($rows | Where-Object { $_ -match ' healthy$' })
    if ($healthy.Count -ge $expected) { break }
    if ((Get-Date) -gt $deadline) {
        $rows | ForEach-Object { Write-Host "    $_" }
        Fail 'بعض الخدمات مو healthy. شوف: docker compose logs <service>'
    }
    Start-Sleep -Seconds 5
}
$rows | ForEach-Object { Write-Ok $_ }

# 6. فحص الصحة العميق: يتأكد من النموذج والـMCP بدون ما يرسل سؤال ---------------
Write-Step 'فحص الـAI service (النموذج والـMCP، بدون سؤال)'
$deadline = (Get-Date).AddSeconds(60)
while ($true) {
    try { $health = Invoke-RestMethod -Uri 'http://localhost:8001/health?deep=true' -TimeoutSec 15 } catch { $health = $null }
    if ($health -and $health.provider -eq $provider -and $health.checks.llm -eq 'ok' -and $health.checks.mcp -like 'ok*') { break }
    if ((Get-Date) -gt $deadline) {
        $state = $health | ConvertTo-Json -Compress
        if ($provider -eq 'groq') { Fail "Groq مو جاهز: $state. جرّب الاحتياط: demo-start.ps1 -UseOllama" }
        Fail "الـAI service مو جاهز: $state"
    }
    Start-Sleep -Seconds 3
}
Write-Ok "provider=$($health.provider)  llm=$($health.checks.llm)  mcp=$($health.checks.mcp)"

# 7. سؤال واحد للتأكد إن النموذج يرد (ومع Ollama يحمّله في الذاكرة) -------------
if ($SkipWarmup) {
    Write-Ok 'بدون سؤال تسخين (-NoWarmup)'
} else {
    if ($provider -eq 'groq') {
        Write-Step 'سؤال واحد للتأكد إن مفتاح Groq يشتغل'
        $timeout = 90
    } else {
        Write-Step 'سؤال تسخين للنموذج المحلي (حتى دقيقتين أول مرة)'
        $timeout = 300
    }
    $body = [System.Text.Encoding]::UTF8.GetBytes((@{ question = 'أعطني تفاصيل HB-LAP-1001' } | ConvertTo-Json -Compress))
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        Invoke-RestMethod -Uri 'http://localhost:8001/api/ask' -Method Post -Body $body `
            -ContentType 'application/json; charset=utf-8' -TimeoutSec $timeout | Out-Null
        Write-Ok ("الرد وصل في {0:N0} ثانية" -f $watch.Elapsed.TotalSeconds)
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($provider -eq 'groq' -and $code -eq 429) {
            Fail 'Groq مشغول (وصلنا الحد). انتظر دقيقة، أو بدّل للاحتياط: demo-start.ps1 -UseOllama'
        }
        Fail "السؤال فشل: $($_.Exception.Message)"
    }
}

Write-Host ''
Write-Host '============================================' -ForegroundColor Green
Write-Host "  جاهز للعرض (النموذج: $provider)" -ForegroundColor Green
Write-Host '  Backoffice : http://localhost:8000' -ForegroundColor Green
Write-Host '  صفحة العميل: http://localhost:8080' -ForegroundColor Green
if ($provider -eq 'groq') {
    Write-Host '  اتركوا دقيقة بين كل سؤالين للذكاء الاصطناعي' -ForegroundColor Green
}
Write-Host '============================================' -ForegroundColor Green
