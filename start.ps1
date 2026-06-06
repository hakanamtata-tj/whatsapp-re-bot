Write-Host "Starting Real Estate Lead Bot..." -ForegroundColor Cyan

$bot = Start-Process powershell -ArgumentList "-NoExit -Command `"cd '$PSScriptRoot'; uvicorn main:app --reload --host 0.0.0.0 --port 8001`"" -WindowStyle Normal -PassThru

Start-Sleep -Seconds 3

$ngrokPath = Join-Path (Split-Path $PSScriptRoot -Parent) "ngrok.exe"
if (Test-Path $ngrokPath) {
    $ngrok = Start-Process powershell -ArgumentList "-NoExit -Command `"cd '$PSScriptRoot'; & '$ngrokPath' http 8001`"" -WindowStyle Normal -PassThru
} else {
    Write-Host "ngrok.exe not found. Running without tunnel." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "✅ RE Bot started (port 8001)" -ForegroundColor Green
Write-Host "✅ Dashboard: http://localhost:8001/dashboard?key=changeme" -ForegroundColor Yellow
Write-Host ""
Write-Host "Press any key to stop..." -ForegroundColor Cyan
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")

if ($bot) { Stop-Process -Id $bot.Id -Force -ErrorAction SilentlyContinue }
if ($ngrok) { Stop-Process -Id $ngrok.Id -Force -ErrorAction SilentlyContinue }
Write-Host "Stopped." -ForegroundColor Red
