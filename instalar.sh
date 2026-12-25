#!/usr/bin/env sh
# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only
# Instalador global no-editable de Guarda Tokens (`gt`) para Linux/macOS.

set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

PY=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
            PY="$cand"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "[ERROR] Se requiere Python 3.10 o superior en PATH." >&2
    echo "En Ubuntu/Debian: sudo apt install python3 python3-pip" >&2
    echo "En macOS: brew install python" >&2
    exit 1
fi

echo "[1/3] Instalando Guarda Tokens (gt) de forma global no-editable..."
if ! "$PY" -m pip install . --no-build-isolation --no-deps; then
    echo "[INFO] Reintentando con resolucion automatica de setuptools..."
    "$PY" -m pip install .
fi

echo "[2/3] Guardando puntero del repositorio e integrando agentes locales..."
"$PY" -m guarda_tokens.cli setup --project-root "$SCRIPT_DIR" --no-install

echo "[3/3] Verificando entorno con 'gt doctor'..."
"$PY" -m guarda_tokens.cli doctor

echo ""
echo "Listo. Ya puedes usar 'gt' desde cualquier carpeta (p. ej. 'gt stats' o 'gt doctor')."
echo "Nota: 'git' solo es necesario para 'gt update' y 'node' solo para 'gt verify --js'."
