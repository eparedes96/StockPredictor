# Envoltorio fino (ADR 0015) del lanzamiento semanal del archivo de predicciones (CV-4, ADR 0044).
# Lanzar despues de las 18:00 (Madrid) con el repo en C:\dev\StockPredictor. Quien lo programa
# (Task Scheduler u otro) es una decision abierta; este script no programa nada.
# Uso: .\scripts\weekly_baselines.ps1 -BaseSnapshot 2026-11-26 [-Bolsamania 2026-11-28]
#      [-Verdict ruta\verdict.json -Package ruta\paquete]
# Sin -Verdict se lanza con --legacy-no-gate (ADR 0062): el interim de refresh-prices no deriva de
# un paquete validado, y queda anotado en el run. Con -Verdict, el paquete debe declarar ese interim.
param(
    [Parameter(Mandatory = $true)] [string[]] $BaseSnapshot,
    [string] $Bolsamania = "",
    [string] $Verdict = "",
    [string] $Package = ""
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$refresh = @("run", "stockpredictor", "refresh-prices")
foreach ($b in $BaseSnapshot) { $refresh += @("--base-snapshot", $b) }
if ($Bolsamania -ne "") { $refresh += @("--bolsamania-snapshot", $Bolsamania) }
uv @refresh
if ($LASTEXITCODE -ne 0) { Write-Error "refresh-prices fallo ($LASTEXITCODE): no se predice"; exit $LASTEXITCODE }
$predict = @("run", "stockpredictor", "predict-baselines")
if ($Verdict -ne "") {
    $predict += @("--verdict", $Verdict)
    if ($Package -ne "") { $predict += @("--package", $Package) }
} else { $predict += "--legacy-no-gate" }
uv @predict
exit $LASTEXITCODE
