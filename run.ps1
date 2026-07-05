# Bring up the full stack (Ollama + model pull + API) and wait for health.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env from .env.example"
}

Write-Host "Starting stack (first run pulls gemma3:4b, ~3GB)..."
docker compose up -d --build

Write-Host "Waiting for API health..."
for ($i = 0; $i -lt 60; $i++) {
    try {
        $r = Invoke-RestMethod -Uri http://localhost:8000/health -TimeoutSec 3
        Write-Host "API is up: http://localhost:8000"
        $r | ConvertTo-Json
        exit 0
    } catch {
        Start-Sleep -Seconds 2
    }
}

Write-Host "API did not become healthy. Check: docker compose logs api"
exit 1
