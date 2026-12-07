# Arranca toda la demo de TRAZA en una PC con Windows.
#
# Uso: doble clic en iniciar_demo.cmd (en la raíz del proyecto)
#   o: powershell -ExecutionPolicy Bypass -File scripts\iniciar_demo.ps1
#
# Primero revisa el .env y Docker. Luego levanta la base y aplica las migraciones.
# Después carga los usuarios de prueba y abre la web y el worker y el bot
# cada uno en su ventana. Al final abre el navegador.

param(
    # Para no abrir el navegador al terminar
    [switch]$SinNavegador
)

# Con "Stop" PowerShell 5.1 corta el script si docker escribe un aviso en stderr.
# Por eso revisamos a mano el código de salida de cada comando
$ErrorActionPreference = "Continue"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz

$Python = Join-Path $Raiz ".venv\Scripts\python.exe"
$Puerto = 8000
$UrlWeb = "http://localhost:$Puerto"

function Paso([string]$Numero, [string]$Texto) {
    Write-Host ""
    Write-Host "[$Numero] $Texto" -ForegroundColor Cyan
}

function Detener([string]$Mensaje) {
    Write-Host ""
    Write-Host "No se pudo iniciar la demo: $Mensaje" -ForegroundColor Red
    Write-Host ""
    Read-Host "Pulsa Enter para cerrar"
    exit 1
}

# Lee el .env como texto. Solo nos interesa saber si una variable tiene valor
function Leer-Env([string]$Ruta) {
    $valores = @{}
    foreach ($linea in Get-Content $Ruta -Encoding UTF8) {
        if ($linea -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') {
            $valores[$Matches[1]] = $Matches[2].Trim()
        }
    }
    return $valores
}

function Abrir-Ventana([string]$Titulo, [string]$Argumentos) {
    $comando = "`$host.UI.RawUI.WindowTitle = 'TRAZA · $Titulo'; " +
               "Set-Location '$Raiz'; & '$Python' $Argumentos"
    Start-Process powershell -ArgumentList "-NoExit", "-NoProfile", "-Command", $comando | Out-Null
}

Write-Host "=== TRAZA · arranque de la demo ===" -ForegroundColor Green

# 1. Lo que tiene que existir antes de empezar
Paso "1/6" "Revisando el entorno de Python y el archivo .env"
if (-not (Test-Path $Python)) {
    Detener "falta el entorno virtual. Créalo con: python -m venv .venv  y luego  .venv\Scripts\pip install -r requirements.txt"
}
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Detener "no había .env, así que copié .env.example. Llena SECRET_KEY, SEED_PASSWORD y, si usas Telegram, TELEGRAM_BOT_TOKEN. Luego vuelve a ejecutar."
}
$Env = Leer-Env ".env"
foreach ($obligatoria in @("SECRET_KEY", "DATABASE_URL", "SEED_PASSWORD")) {
    if (-not $Env[$obligatoria]) { Detener "en el .env falta $obligatoria." }
}
$Canal = if ($Env["NOTIFICATION_PROVIDER"]) { $Env["NOTIFICATION_PROVIDER"] } else { "simulated" }
if ($Canal -eq "telegram" -and -not $Env["TELEGRAM_BOT_TOKEN"]) {
    Detener "elegiste NOTIFICATION_PROVIDER=telegram pero falta TELEGRAM_BOT_TOKEN. Crea tu bot con @BotFather o usa NOTIFICATION_PROVIDER=simulated."
}
Write-Host "    Canal de avisos: $Canal"

# 2. Docker tiene que estar encendido para la base de datos
Paso "2/6" "Revisando Docker"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    # Si Docker Desktop está cerrado lo abrimos y esperamos a que el motor arranque
    $DockerDesktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $DockerDesktop)) {
        Detener "Docker no responde y no encontré Docker Desktop. Instálalo o ábrelo a mano y vuelve a ejecutar."
    }
    Write-Host "    Docker Desktop estaba cerrado. Lo abro y espero (hasta 2 minutos)..."
    Start-Process $DockerDesktop | Out-Null
    $listo = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 2
        docker info *> $null
        if ($LASTEXITCODE -eq 0) { $listo = $true; break }
    }
    if (-not $listo) {
        Detener "Docker Desktop no terminó de arrancar. Espera a que diga 'Engine running' y vuelve a ejecutar."
    }
}
Write-Host "    Docker listo"

# Si TRAZA ya corre completo en Docker, otra web y otro bot aquí chocarían con esos
$enDocker = docker ps --filter "name=^traza-(web|worker|bot)$" --format "{{.Names}}" 2>$null
if ($enDocker) {
    Detener "TRAZA ya corre en Docker ($($enDocker -join ', ')). Úsala en $UrlWeb o apágala con: docker compose stop web worker bot"
}

# 3. La base de datos. Esperamos a que acepte conexiones antes de seguir
Paso "3/6" "Levantando la base de datos"
docker compose up -d db
if ($LASTEXITCODE -ne 0) { Detener "docker compose no pudo levantar la base." }
$lista = $false
for ($i = 0; $i -lt 30; $i++) {
    $estado = docker inspect --format "{{.State.Health.Status}}" traza-db 2>$null
    if ($estado -eq "healthy") { $lista = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $lista) { Detener "la base no quedó lista en 60 segundos. Revisa Docker Desktop." }
Write-Host "    Base lista"

# 4. Migraciones y usuarios de prueba. El seed no duplica nada si ya existen
Paso "4/6" "Aplicando migraciones y cargando usuarios de prueba"
& $Python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { Detener "fallaron las migraciones." }
& $Python -m backend.scripts.seed
if ($LASTEXITCODE -ne 0) { Detener "falló el seed." }

# 5. Si ya hay algo en el puerto no abrimos otra web encima
Paso "5/6" "Abriendo la web, el worker y el bot en ventanas separadas"
$ocupado = Get-NetTCPConnection -LocalPort $Puerto -State Listen -ErrorAction SilentlyContinue
if ($ocupado) {
    Detener "el puerto $Puerto ya está en uso. Puede que la demo ya esté abierta: ciérrala con detener_demo.cmd y vuelve a intentar."
}
Abrir-Ventana "web" "-m uvicorn backend.main:app --port $Puerto"
Abrir-Ventana "worker" "-m backend.workers.process_outbox"
if ($Canal -eq "telegram") {
    Abrir-Ventana "bot de Telegram" "-m backend.workers.telegram_bot"
} else {
    Write-Host "    Sin bot: los avisos se ven en el simulador ($UrlWeb/simulador)"
}

# 6. Esperamos a que la web responda en /health
# El primer arranque del día puede tardar porque Python carga todo en frío
Paso "6/6" "Esperando a que la web responda (puede tardar hasta un minuto y medio)"
$salud = $null
for ($i = 0; $i -lt 90; $i++) {
    try {
        $salud = Invoke-RestMethod "$UrlWeb/health" -TimeoutSec 2
        break
    } catch {
        if ($i -gt 0 -and $i % 10 -eq 0) { Write-Host "    sigo esperando... ($i s)" }
        Start-Sleep -Seconds 1
    }
}
if (-not $salud) { Detener "la web no respondió en 90 segundos. Mira la ventana 'TRAZA · web' para ver el error." }

Write-Host ""
Write-Host "=== Demo lista ===" -ForegroundColor Green
Write-Host "  Web:        $UrlWeb"
Write-Host "  Estado:     base $($salud.database) · worker $($salud.worker.status)"
Write-Host "  Usuarios:   solicitante1@traza.test, tecnico1@traza.test, admin@traza.test"
Write-Host "  Contraseña: la que dice SEED_PASSWORD en tu .env"
Write-Host "  Para cerrar todo: doble clic en detener_demo.cmd"
if (-not $SinNavegador) { Start-Process $UrlWeb }
Write-Host ""
Read-Host "Pulsa Enter para cerrar esta ventana (la demo sigue corriendo)"
