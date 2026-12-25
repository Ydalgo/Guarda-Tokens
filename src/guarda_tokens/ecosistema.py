# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Contrato unificado del ecosistema (`gt/v1`) y diagnostico `gt doctor`.

Alinea `gt` con los otros pilares locales (`gtm` y `norma`) sin romper la
compatibilidad hacia atras:
- Envelope opcional `--envelope` con forma `{"schema": "gt/v1", "ok": bool, ...}`.
- Salida compacta opcional `--compact` en 1 linea para maximo ahorro de tokens.
- Diagnostico `diagnosticar_ecosistema()` (`gt doctor` y `GET /api/doctor`).
- Informacion de version `obtener_version_info()` (`gt version`).
"""

from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from guarda_tokens import __version__
from guarda_tokens.actualizador import (
    auto_sincronizar_integraciones_si_desactualizadas,
    detectar_raiz_proyecto,
)
from guarda_tokens.configuracion import (
    RUTA_ALMACEN_CRUDO,
    RUTA_DATOS_DEFECTO,
    RUTA_DB_AUDITOR,
    RUTA_DIR_JOBS,
    ruta_config_usuario,
)
from guarda_tokens.estadisticas import resolver_ruta_db_estadisticas
from guarda_tokens.dependencias import HERRAMIENTAS_EXTERNAS_OPCIONALES

SCHEMA_ECOSISTEMA = "gt/v1"


def envolver_salida(
    res: dict[str, Any],
    *,
    comando: str,
    version: str = __version__,
) -> dict[str, Any]:
    """Envuelve un resultado plano de `gt` en el contrato unificado `gt/v1`."""
    ok = bool(res.get("ok", True))
    if ok:
        return {
            "schema": SCHEMA_ECOSISTEMA,
            "ok": True,
            "tool": "gt",
            "version": version,
            "command": comando,
            "data": res,
        }
    return {
        "schema": SCHEMA_ECOSISTEMA,
        "ok": False,
        "tool": "gt",
        "version": version,
        "command": comando,
        "error": {
            "code": str(res.get("code") or "GT_ERROR"),
            "message": str(res.get("error") or "Error desconocido"),
            "sugerencia": res.get("sugerencia"),
        },
        "data": res,
    }


def obtener_version_info() -> dict[str, Any]:
    """Devuelve version de `gt` y disponibilidad de herramientas del ecosistema."""
    herramientas = {
        nombre: shutil.which(info["ejecutable"]) is not None
        for nombre, info in HERRAMIENTAS_EXTERNAS_OPCIONALES.items()
    }
    return {
        "ok": True,
        "schema": SCHEMA_ECOSISTEMA,
        "tool": "gt",
        "version": __version__,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "plataforma": platform.system(),
        "ecosistema": herramientas,
    }


def _verificar_dir_escribible(ruta: Path) -> bool:
    try:
        ruta.mkdir(parents=True, exist_ok=True)
        prueba = ruta / ".gt_doctor_write_check"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def diagnosticar_ecosistema() -> dict[str, Any]:
    """Inspecciona salud local de `gt` y conexion con `gtm`, `norma` y `node`."""
    python_ok = sys.version_info >= (3, 10)
    datos_escribible = _verificar_dir_escribible(RUTA_DATOS_DEFECTO)
    jobs_escribible = _verificar_dir_escribible(RUTA_DIR_JOBS)

    herramientas: dict[str, dict[str, Any]] = {}
    recomendaciones: list[str] = []

    for nombre, info in HERRAMIENTAS_EXTERNAS_OPCIONALES.items():
        ruta_bin = shutil.which(info["ejecutable"])
        disponible = ruta_bin is not None
        herramientas[nombre] = {
            "disponible": disponible,
            "ruta": ruta_bin,
            "delegacion": info["delegacion"],
        }
        if not disponible and nombre in ("gtm", "norma"):
            recomendaciones.append(
                f"Opcional: '{nombre}' no esta en PATH (no es obligatorio para usar `gt`)."
            )

    if not python_ok:
        recomendaciones.append("Actualiza Python a 3.10 o superior.")
    if not datos_escribible or not jobs_escribible:
        recomendaciones.append(
            f"Verifica permisos de escritura en '{RUTA_DATOS_DEFECTO}' (o ajusta GT_DATA_DIR)."
        )

    integraciones = auto_sincronizar_integraciones_si_desactualizadas()
    integraciones_actualizadas = [
        item["agente"] for item in integraciones if item.get("accion") == "actualizado"
    ]
    pkg_file = Path(__file__).resolve()
    en_site_packages = "site-packages" in pkg_file.parts or "dist-packages" in pkg_file.parts
    raiz_proyecto = detectar_raiz_proyecto()
    stats_db = resolver_ruta_db_estadisticas()

    ok = python_ok and datos_escribible and jobs_escribible
    return {
        "ok": ok,
        "schema": SCHEMA_ECOSISTEMA,
        "tool": "gt",
        "version": __version__,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "plataforma": platform.system(),
        "instalacion": {
            "modo": "global_no_editable" if en_site_packages else "editable_o_fuente",
            "paquete_ruta": str(pkg_file.parent),
            "project_root": str(raiz_proyecto),
            "project_root_valido": (raiz_proyecto / "pyproject.toml").is_file(),
            "config_usuario": str(ruta_config_usuario()),
        },
        "rutas": {
            "datos": str(RUTA_DATOS_DEFECTO),
            "datos_escribible": datos_escribible,
            "jobs": str(RUTA_DIR_JOBS),
            "jobs_escribible": jobs_escribible,
            "auditor_db_existe": RUTA_DB_AUDITOR.is_file(),
            "almacen_crudo_existe": RUTA_ALMACEN_CRUDO.is_file(),
            "estadisticas_db": str(stats_db),
            "estadisticas_db_existe": stats_db.is_file(),
        },
        "herramientas": herramientas,
        "integraciones": integraciones,
        "integraciones_actualizadas": integraciones_actualizadas,
        "recomendaciones": recomendaciones,
    }
