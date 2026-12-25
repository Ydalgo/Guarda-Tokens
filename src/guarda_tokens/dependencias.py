# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Registro canonico de dependencias internas y externas opcionales.

Garantiza el principio de cero dependencias externas obligatorias (solo
biblioteca estandar de Python 3.10+) y declara que operaciones se delegan
a herramientas especializadas como `gtm` (GitHub Token Manager).
"""

from __future__ import annotations

import platform
import shutil
import sys
from typing import Any

# Ningun paquete externo de PyPI es obligatorio.
DEPENDENCIAS_EXTERNAS_OBLIGATORIAS: tuple[str, ...] = ()

# Registro canonico de modulos internos y su capa/responsabilidad unica.
MODULOS_INTERNOS: dict[str, dict[str, str]] = {
    "configuracion": {
        "capa": "base",
        "responsabilidad": "Fuente unica de constantes, rutas, overrides GT_* y utilidades puras (hash, SQLite RO, UTC).",
    },
    "dependencias": {
        "capa": "base",
        "responsabilidad": "Registro canonico de modulos internos y herramientas externas opcionales.",
    },
    "ecosistema": {
        "capa": "base",
        "responsabilidad": "Contrato unificado gt/v1 (--envelope, --compact), diagnostico `gt doctor` y versionado del ecosistema.",
    },
    "actualizador": {
        "capa": "infraestructura",
        "responsabilidad": "Autoactualizacion desde GitHub (`gt update`) y sincronizacion de integraciones.",
    },
    "herramientas_ahorro": {
        "capa": "dominio",
        "responsabilidad": "Herramientas compactas JSON (symbols, search, log, verify, sql).",
    },
    "adaptadores": {
        "capa": "dominio",
        "responsabilidad": "Interfaz normalizada multi-agente (Antigravity real; OpenCode/Claude Code preparados).",
    },
    "auditor": {
        "capa": "dominio",
        "responsabilidad": "Auditoria SQLite con tokens reales y modo --privacy-strict.",
    },
    "almacen_crudo": {
        "capa": "persistencia",
        "responsabilidad": "Almacen SQLite crudo idempotente y captura de DDL en modo solo lectura sobre fuentes.",
    },
    "estadisticas": {
        "capa": "persistencia",
        "responsabilidad": "Registro estadistico SQLite del ahorro real de tokens en cada uso de `gt` (`gt stats`, `/api/stats`).",
    },
    "json_reparador": {
        "capa": "nucleo",
        "responsabilidad": "Reparacion determinista de JSON casi valido y validacion de esquemas con errores accionables.",
    },
    "arbol_motor": {
        "capa": "nucleo",
        "responsabilidad": "Router en arbol hibrido con cache ETag en fs.read, fs.tree, telemetria por nodo y delegacion git.gtm.",
    },
    "jobs": {
        "capa": "nucleo",
        "responsabilidad": "Protocolo no bloqueante job.* con contrato 202 FINALIZAR_TURNO, correlacion por job_id y bandeja coalesced.",
    },
    "api": {
        "capa": "transporte",
        "responsabilidad": "API HTTP JSON local ligera (ThreadingHTTPServer).",
    },
    "cli": {
        "capa": "transporte",
        "responsabilidad": "CLI oficial `gt`.",
    },
}

# Herramientas externas opcionales delegadas (nunca duplicadas dentro de `gt`).
HERRAMIENTAS_EXTERNAS_OPCIONALES: dict[str, dict[str, str]] = {
    "gtm": {
        "ejecutable": "gtm",
        "delegacion": "Todas las operaciones Git/GitHub y autenticacion por token.",
    },
    "norma": {
        "ejecutable": "norma",
        "delegacion": "Gobernanza documental, estado, verificacion y auditoria del repositorio.",
    },
    "node": {
        "ejecutable": "node",
        "delegacion": "Comprobacion sintactica rapida (`node --check`) en `gt verify`.",
    },
}


def verificar_dependencias() -> dict[str, Any]:
    """Devuelve un informe JSON compacto del entorno y dependencias declaradas."""
    opcionales = {
        nombre: {
            "disponible": shutil.which(info["ejecutable"]) is not None,
            "delegacion": info["delegacion"],
        }
        for nombre, info in HERRAMIENTAS_EXTERNAS_OPCIONALES.items()
    }
    python_ok = sys.version_info >= (3, 10)
    return {
        "ok": python_ok,
        "plataforma": platform.system(),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "python_minimo": "3.10",
        "dependencias_obligatorias": list(DEPENDENCIAS_EXTERNAS_OBLIGATORIAS),
        "modulos_internos": len(MODULOS_INTERNOS),
        "opcionales": opcionales,
    }
