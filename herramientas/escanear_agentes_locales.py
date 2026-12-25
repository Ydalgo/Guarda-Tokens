# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Escaneo local de solo metadatos para detectar sesiones de agentes de IA.

Comprueba rutas conocidas de Antigravity, Claude Code, OpenCode, Codex,
DeepSeek Harness / CLI, Comet, Gemini CLI, Cursor, Windsurf, Aider, Continue,
Cline / Roo Code, etc., sin leer contenido de prompts ni credenciales.

Devuelve un JSON compacto con los directorios encontrados, numero de archivos
de sesion/log/BD por extension, tamano total y fecha de modificacion mas reciente.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from guarda_tokens.configuracion import (
    DIR_EXCLUIR,
    EXTENSIONES_INTERES,
    MAX_ARCHIVOS_POR_RUTA,
)


def _env_path(nombre: str) -> Path | None:
    val = os.environ.get(nombre)
    return Path(val) if val else None


def _catalogo_agentes() -> dict[str, list[Path]]:
    home = Path.home()
    appdata = _env_path("APPDATA") or (home / "AppData" / "Roaming")
    local = _env_path("LOCALAPPDATA") or (home / "AppData" / "Local")
    xdg_data = _env_path("XDG_DATA_HOME") or (home / ".local" / "share")
    xdg_cfg = _env_path("XDG_CONFIG_HOME") or (home / ".config")

    claude_rutas = [
        home / ".claude" / "projects",
        home / ".claude",
        xdg_cfg / "claude",
        appdata / "Claude",
        local / "Claude",
        local / "Claude-3p",
        local / "Claude-Data",
        local / "AnthropicClaude",
    ]
    packages_dir = local / "Packages"
    try:
        if packages_dir.is_dir():
            for pkg in sorted(packages_dir.iterdir()):
                if "claude" in pkg.name.lower() or "anthropic" in pkg.name.lower():
                    claude_rutas.append(pkg)
    except (PermissionError, OSError):
        pass

    return {
        "antigravity": [
            home / ".gemini" / "antigravity" / "brain",
            home / ".gemini" / "antigravity",
        ],
        "gemini_cli": [
            home / ".gemini" / "tmp",
            home / ".gemini" / "history",
        ],
        "claude_code": claude_rutas,
        "opencode": [
            xdg_data / "opencode",
            xdg_cfg / "opencode",
            home / ".opencode",
            local / "opencode",
            appdata / "opencode",
            appdata / "ai.opencode.desktop",
            appdata / "rune-opencode.stable",
            local / "co.anomaly.opencode",
            local / "rune-opencode.stable",
        ],
        "codex": [
            home / ".codex" / "sessions",
            home / ".codex",
            xdg_data / "codex",
            appdata / "codex",
        ],
        "deepseek_harness": [
            home / ".deepseek",
            home / ".deepseek-harness",
            home / ".dsh",
            xdg_data / "deepseek",
            xdg_data / "deepseek-harness",
            xdg_cfg / "deepseek",
            local / "deepseek",
            appdata / "deepseek",
            appdata / "@deepseek-ai",
        ],
        "comet": [
            local / "Perplexity" / "Comet",
            appdata / "Perplexity" / "Comet",
            home / ".comet",
            xdg_cfg / "comet",
            xdg_data / "comet",
        ],
        "cursor": [
            home / ".cursor",
            appdata / "Cursor" / "User" / "workspaceStorage",
            appdata / "Cursor" / "User" / "globalStorage",
            xdg_cfg / "Cursor" / "User" / "workspaceStorage",
        ],
        "windsurf": [
            home / ".codeium" / "windsurf",
            home / ".windsurf",
            appdata / "Windsurf" / "User" / "globalStorage",
        ],
        "cline_roo": [
            appdata / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev",
            appdata / "Code" / "User" / "globalStorage" / "rooveterinaryinc.roo-cline",
            xdg_cfg / "Code" / "User" / "globalStorage" / "saoudrizwan.claude-dev",
            xdg_cfg / "Code" / "User" / "globalStorage" / "rooveterinaryinc.roo-cline",
        ],
        "continue_dev": [
            home / ".continue" / "sessions",
            home / ".continue",
        ],
        "aider": [
            home / ".aider",
        ],
        "copilot_cli": [
            home / ".copilot",
            appdata / "GitHub Copilot",
            local / "GitHub Copilot",
        ],
    }


def _inspeccionar_directorio(ruta: Path) -> dict[str, Any]:
    """Recopila solo metadatos (conteos, tamano y fecha) sin leer contenido."""
    conteo_ext: Counter[str] = Counter()
    total_archivos = 0
    total_bytes = 0
    max_mtime = 0.0
    truncado = False

    try:
        for raiz, dirs, archivos in os.walk(ruta):
            dirs[:] = [d for d in dirs if d.lower() not in DIR_EXCLUIR]
            for nombre in archivos:
                if total_archivos >= MAX_ARCHIVOS_POR_RUTA:
                    truncado = True
                    break
                ext = Path(nombre).suffix.lower()
                if ext not in EXTENSIONES_INTERES:
                    continue
                fp = Path(raiz) / nombre
                try:
                    st = fp.stat()
                except OSError:
                    continue
                conteo_ext[ext] += 1
                total_archivos += 1
                total_bytes += st.st_size
                if st.st_mtime > max_mtime:
                    max_mtime = st.st_mtime
            if truncado:
                break
    except (PermissionError, OSError) as exc:
        return {"ruta": str(ruta), "accesible": False, "error": type(exc).__name__}

    ultima = (
        datetime.fromtimestamp(max_mtime, tz=timezone.utc).isoformat()
        if max_mtime > 0
        else None
    )
    return {
        "ruta": str(ruta),
        "accesible": True,
        "archivos": total_archivos,
        "tamano_mb": round(total_bytes / (1024 * 1024), 2),
        "por_extension": dict(conteo_ext.most_common()),
        "ultima_modificacion": ultima,
        "limite_alcanzado": truncado,
    }


def _alias_ruta_privada(ruta: Path) -> str:
    """Devuelve la ruta ocultando el directorio de usuario."""
    home = str(Path.home())
    s = str(ruta)
    if s.lower().startswith(home.lower()):
        return "~" + s[len(home):]
    return s


def escanear_agentes(mostrar_rutas_reales: bool = False) -> dict[str, Any]:
    """Escanea todos los agentes conocidos y devuelve solo los encontrados."""
    catalogo = _catalogo_agentes()
    detectados: dict[str, list[dict[str, Any]]] = {}
    no_encontrados: list[str] = []

    for agente, rutas in catalogo.items():
        hallazgos: list[dict[str, Any]] = []
        vistos: set[str] = set()
        for r in rutas:
            clave = str(r).lower()
            if clave in vistos:
                continue
            vistos.add(clave)
            try:
                if not r.is_dir():
                    continue
            except (PermissionError, OSError):
                continue
            info = _inspeccionar_directorio(r)
            if not mostrar_rutas_reales:
                info["ruta"] = _alias_ruta_privada(r)
            hallazgos.append(info)
        if hallazgos:
            detectados[agente] = hallazgos
        else:
            no_encontrados.append(agente)

    return {
        "ok": True,
        "agentes_evaluados": len(catalogo),
        "agentes_detectados": sorted(detectados.keys()),
        "agentes_no_encontrados": sorted(no_encontrados),
        "detalles": detectados,
    }


if __name__ == "__main__":
    print(json.dumps(escanear_agentes(), indent=2, ensure_ascii=False))
