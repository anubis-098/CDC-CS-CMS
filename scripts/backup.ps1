# Back up the PostgreSQL database to backups\ on Windows (Docker Desktop).
# Usage: .\scripts\backup.ps1 [-KeepDays 14]
param([int]$KeepDays = 14)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
function Invoke-Compose {
    & docker compose @args
    if ($LASTEXITCODE -ne 0) { throw "docker compose $args failed (exit $LASTEXITCODE)." }
}
$file = "cdc_claims-$(Get-Date -Format 'yyyyMMdd-HHmmss').dump"
New-Item -ItemType Directory -Force backups | Out-Null
# Copy the dump out of the container: PowerShell redirection would corrupt binary output.
Invoke-Compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/backup.dump'
Invoke-Compose cp db:/tmp/backup.dump "backups/$file"
Invoke-Compose exec -T db rm -f /tmp/backup.dump
Get-ChildItem backups -Filter 'cdc_claims-*.dump' |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) |
    Remove-Item
Write-Output "Saved backups\$file"
