<#
.SYNOPSIS
  يرجّع المستخدمين والمخزون لبيانات الـseed الأصلية بعد البروفة أو العرض.

.DESCRIPTION
  - يحذف المستخدمين اللي انضافوا بعد الـseed (مثل حساب الديمو).
  - يرجّع موظفي الـseed نشطين وفي فروعهم الأصلية.
  - يرجّع كميات المخزون في الفروع الثلاثة لقيم الـseed، ويحذف أي منتج انضاف بعدها.
  - ما يلمس: الأدمن، والفروع، وكلمات المرور، وأي خدمة ثانية.
  يطلب تأكيد قبل التنفيذ، إلا إذا مرّرت -Force.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\demo-reset.ps1
#>
param([switch]$Force)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$state = docker compose ps --format '{{.Service}} {{.Health}}' 2>$null | Where-Object { $_ -match '^backoffice ' }
if ($state -notmatch 'healthy') {
    Write-Host 'خدمة backoffice مو شغّالة. شغّل أولاً: .\scripts\demo-start.ps1 أو docker compose up -d' -ForegroundColor Red
    exit 1
}

Write-Host 'هذا يرجّع قاعدة البيانات لبيانات الـseed:' -ForegroundColor Yellow
Write-Host '  - يحذف المستخدمين اللي انضافوا بعد الـseed'
Write-Host '  - يرجّع موظفي الفروع نشطين وفي فروعهم'
Write-Host '  - يرجّع كميات المخزون لقيم الـseed'
Write-Host '  - ما يلمس الأدمن ولا الفروع ولا كلمات المرور'
if (-not $Force) {
    $answer = Read-Host 'اكتب yes للتأكيد'
    if ($answer -ne 'yes') { Write-Host 'انلغى. ما تغيّر شي.'; exit 0 }
}

docker compose exec -T backoffice flask --app wsgi demo-reset --yes
if ($LASTEXITCODE -ne 0) { Write-Host 'demo-reset فشل.' -ForegroundColor Red; exit 1 }

Write-Host "`nالمخزون الحين:" -ForegroundColor Cyan
# الـSQL يروح عبر stdin: PowerShell 5.1 يشيل علامات " من داخل وسائط الأوامر الخارجية
'select b.name as branch, s.product_sku, s.quantity from stock s join branches b on b.id = s.branch_id order by b.name, s.product_sku;' |
    docker compose exec -T db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
Write-Host 'المستخدمون:' -ForegroundColor Cyan
'select u.username, u.role, b.name as branch, u.deleted_at is not null as deleted from users u left join branches b on b.id = u.branch_id order by u.role, u.username;' |
    docker compose exec -T db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
