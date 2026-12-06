# Cierra la web, el worker y el bot que abrió iniciar_demo.
#
# Uso: doble clic en detener_demo.cmd
#   o: powershell -ExecutionPolicy Bypass -File scripts\detener_demo.ps1 [-TambienBase]
#
# La base de datos queda encendida para que el próximo arranque sea rápido.
# Con -TambienBase también se detiene el contenedor de PostgreSQL.

param(
    [switch]$TambienBase
)

$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz

# Solo cerramos procesos de TRAZA: los reconocemos por el comando con que se abrieron
$patrones = @("uvicorn backend.main:app", "backend.workers.process_outbox", "backend.workers.telegram_bot")
$cerrados = 0
foreach ($proceso in Get-CimInstance Win32_Process) {
    $linea = $proceso.CommandLine
    if (-not $linea) { continue }
    foreach ($patron in $patrones) {
        if ($linea -like "*$patron*") {
            Stop-Process -Id $proceso.ProcessId -Force -ErrorAction SilentlyContinue
            $cerrados++
            break
        }
    }
}
Write-Host "Procesos de TRAZA cerrados: $cerrados"

if ($TambienBase) {
    docker compose stop db
    Write-Host "Base de datos detenida."
}

Write-Host "Listo. Las ventanas 'TRAZA · ...' ya se pueden cerrar."
Start-Sleep -Seconds 2
