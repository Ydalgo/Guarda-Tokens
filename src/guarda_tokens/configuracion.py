# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Fuente unica de constantes, rutas, overrides y utilidades puras de Guarda Tokens.

Centraliza la configuracion compartida (con soporte opcional de variables de
entorno `GT_*`) y utilidades base sin acoplamiento entre modulos de dominio
(DRY, KISS).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Carpetas de usuario (separacion codigo vs datos, compatible Windows/Linux)
# ---------------------------------------------------------------------------


def dir_datos_usuario() -> Path:
    """Devuelve la carpeta estandar de datos del usuario (override: `GT_USER_DATA_DIR`)."""
    env_dir = os.environ.get("GT_USER_DATA_DIR")
    if env_dir and env_dir.strip():
        return Path(env_dir)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base and base.strip():
            return Path(base) / "guarda-tokens"
    return Path.home() / ".local" / "share" / "guarda-tokens"


def dir_config_usuario() -> Path:
    """Devuelve la carpeta estandar de configuracion del usuario (override: `GT_CONFIG_DIR`)."""
    env_dir = os.environ.get("GT_CONFIG_DIR")
    if env_dir and env_dir.strip():
        return Path(env_dir)
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base and base.strip():
            return Path(base) / "guarda-tokens"
    return Path.home() / ".config" / "guarda-tokens"


# ---------------------------------------------------------------------------
# Rutas por defecto (con overrides opcionales por variable de entorno)
# ---------------------------------------------------------------------------

RUTA_DATOS_DEFECTO = Path(os.environ.get("GT_DATA_DIR") or "datos")
RUTA_DB_AUDITOR = Path(os.environ.get("GT_AUDIT_DB") or (RUTA_DATOS_DEFECTO / "historico_prompts.db"))
RUTA_ALMACEN_CRUDO = Path(os.environ.get("GT_RAW_DB") or (RUTA_DATOS_DEFECTO / "almacen_crudo.db"))
RUTA_DIR_JOBS = Path(os.environ.get("GT_JOBS_DIR") or (RUTA_DATOS_DEFECTO / "jobs"))
RUTA_CONFIG_USUARIO = dir_config_usuario() / "config.json"
RUTA_DB_ESTADISTICAS = Path(
    os.environ.get("GT_STATS_DB") or (dir_datos_usuario() / "estadisticas_ahorro.db")
)
ESTADISTICAS_ACTIVAS = os.environ.get("GT_STATS_ENABLED", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

RUTA_BRAIN_ANTIGRAVITY = Path.home() / ".gemini" / "antigravity" / "brain"
RUTA_CLAUDE_DEFECTO = Path.home() / ".claude" / "projects"
RUTA_OPENCODE_DEFECTO = Path.home() / ".local" / "share" / "opencode"

# ---------------------------------------------------------------------------
# API HTTP local
# ---------------------------------------------------------------------------

API_HOST_DEFECTO = os.environ.get("GT_API_HOST") or "127.0.0.1"
API_PORT_DEFECTO = int(os.environ.get("GT_API_PORT") or 8787)
API_PORT_FALLBACK_INTENTOS = max(1, int(os.environ.get("GT_API_PORT_FALLBACK_ATTEMPTS") or 20))
RUTA_RUNTIME_API = Path(os.environ.get("GT_RUNTIME_FILE") or (RUTA_DATOS_DEFECTO / "runtime.json"))

# ---------------------------------------------------------------------------
# Escaner e ingesta cruda
# ---------------------------------------------------------------------------

EXTENSIONES_INTERES = frozenset({".jsonl", ".json", ".db", ".sqlite", ".sqlite3", ".log"})
MAX_ARCHIVOS_POR_RUTA = int(os.environ.get("GT_SCAN_MAX_FILES") or 5000)
MAX_BYTES_ARCHIVO_DEFECTO = int(os.environ.get("GT_MAX_FILE_BYTES") or (150 * 1024 * 1024))
MAX_FILAS_TABLA_DEFECTO = int(os.environ.get("GT_MAX_TABLE_ROWS") or 200_000)
TABLAS_SENSIBLES_DEFECTO = frozenset({"credential", "account", "account_state", "auth", "oauth_token"})
DIR_EXCLUIR = frozenset(
    {
        "cache",
        "code cache",
        "gpucache",
        "cacheddata",
        "node_modules",
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "runtime",
        "binarios",
        "datos",
        "compilaciones",
        "dist",
        "build",
        "blob_storage",
        "service worker",
        "indexeddb",
    }
)

# ---------------------------------------------------------------------------
# Contrato de tareas no-bloqueantes (job.*)
# ---------------------------------------------------------------------------

SYNC_WAIT_MS_DEFECTO = int(os.environ.get("GT_SYNC_WAIT_MS") or 8000)
JOB_TIMEOUT_S_DEFECTO = int(os.environ.get("GT_JOB_TIMEOUT_S") or 120)
MAX_DETALLE_CHARS = int(os.environ.get("GT_MAX_DETAIL_CHARS") or 600)

# ---------------------------------------------------------------------------
# Utilidades puras compartidas
# ---------------------------------------------------------------------------


def ahora_utc_iso() -> str:
    """Devuelve la fecha/hora actual en UTC formato ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


def sha256_texto(texto: str) -> str:
    """Calcula el digest SHA-256 hexadecimal de una cadena UTF-8."""
    return hashlib.sha256(texto.encode("utf-8", errors="replace")).hexdigest()


def sha256_archivo(ruta: Path) -> str:
    """Calcula el digest SHA-256 de un archivo por bloques de 1 MiB."""
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        while True:
            bloque = f.read(1024 * 1024)
            if not bloque:
                break
            h.update(bloque)
    return h.hexdigest()


def abrir_sqlite_ro(ruta: Path) -> sqlite3.Connection:
    """Abre una base SQLite estrictamente en modo solo lectura."""
    uri = f"file:{Path(ruta).resolve()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def ruta_config_usuario() -> Path:
    """Resuelve la ruta efectiva de `config.json` del usuario."""
    return dir_config_usuario() / "config.json"


def leer_config_usuario(ruta: Optional[Path] = None) -> dict[str, Any]:
    """Lee la configuracion persistente del usuario; devuelve `{}` si no existe o es invalida."""
    p = ruta or ruta_config_usuario()
    try:
        if not p.is_file():
            return {}
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_config_usuario(datos: dict[str, Any], ruta: Optional[Path] = None) -> bool:
    """Actualiza la configuracion persistente del usuario de forma segura."""
    p = ruta or ruta_config_usuario()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        actual = leer_config_usuario(p)
        actual.update(datos)
        p.write_text(json.dumps(actual, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def obtener_project_root(fallback_file: Optional[Path] = None) -> Path:
    """Resuelve la raiz del repositorio origen (`GT_PROJECT_ROOT` -> `config.json` -> fallback)."""
    env_root = os.environ.get("GT_PROJECT_ROOT")
    if env_root and env_root.strip():
        return Path(env_root).expanduser()
    cfg = leer_config_usuario()
    cfg_root = cfg.get("project_root")
    if cfg_root and isinstance(cfg_root, str) and cfg_root.strip():
        return Path(cfg_root).expanduser()
    ref = Path(fallback_file).resolve() if fallback_file is not None else Path(__file__).resolve()
    return ref.parents[2]
