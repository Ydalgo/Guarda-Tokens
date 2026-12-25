# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only
# Instalador global no-editable de Guarda Tokens (`gt`) para Windows.

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

function Get-PythonCmd {
    foreach ($cand in @(@("python"), @("py", "-3"))) {
        $bin = $cand[0]
        if (Get-Command $bin -ErrorAction SilentlyContinue) {
            $argsCheck = @()
            if ($cand.Count -gt 1) { $argsCheck += $cand[1..($cand.Count - 1)] }
            $argsCheck += @("-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)")
            & $bin @argsCheck 2>$null
            if ($LASTEXITCODE -eq 0) {
                return ,$cand
            }
        }
    }
    return $null
}

$Py = Get-PythonCmd
if (-not $Py) {
    Write-Host "[ERROR] Se requiere Python 3.10 o superior en PATH." -ForegroundColor Red
    Write-Host "Instalalo desde https://www.python.org/downloads/ o con: winget install Python.Python.3.12"
    exit 1
}

$PyBin = $Py[0]
$PyPrefix = @()
if ($Py.Count -gt 1) { $PyPrefix = $Py[1..($Py.Count - 1)] }

Write-Host "[1/3] Instalando Guarda Tokens (`gt`) de forma global no-editable..." -ForegroundColor Cyan
& $PyBin @PyPrefix -m pip install . --no-build-isolation --no-deps
if ($LASTEXITCODE -ne 0) {
    Write-Host "[INFO] Reintentando con resolucion automatica de setuptools..." -ForegroundColor Yellow
    & $PyBin @PyPrefix -m pip install .
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Fallo la instalacion de Guarda Tokens." -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Write-Host "[2/3] Guardando puntero del repositorio e integrando agentes locales..." -ForegroundColor Cyan
& $PyBin @PyPrefix -m guarda_tokens.cli setup --project-root "$RepoRoot" --no-install
if ($LASTEXITCODE -ne 0) {
    Write-Host "[AVISO] 'gt setup' termino con codigo $LASTEXITCODE." -ForegroundColor Yellow
}

Write-Host "[3/3] Verificando entorno con 'gt doctor'..." -ForegroundColor Cyan
& $PyBin @PyPrefix -m guarda_tokens.cli doctor

Write-Host ""
Write-Host "Listo. Ya puedes usar 'gt' desde cualquier carpeta (p. ej. 'gt stats' o 'gt doctor')." -ForegroundColor Green
Write-Host "Nota: 'git' solo es necesario para 'gt update' y 'node' solo para 'gt verify --js'."
