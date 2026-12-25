# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Autoactualizador e integrador de agentes para `gt`.

Alineado con la convencion de `gtm update` (`--check`, `--no-pull`, `--no-integrations`):
- Comprueba o ejecuta `git pull --ff-only` sobre el repositorio de `gt`.
- Informa disponibilidad de herramientas opcionales del ecosistema (`gtm`, `norma`)
  en `PATH`, sin obligar a tenerlas ni descargarlas automaticamente.
- Sincroniza de forma no destructiva las plantillas de integracion de
  `recursos/integraciones/` en los agentes locales detectados
  (`antigravity`, `opencode`, `codex`, `claude_code`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from guarda_tokens import __version__
from guarda_tokens.configuracion import (
    ahora_utc_iso,
    guardar_config_usuario,
    leer_config_usuario,
    obtener_project_root,
)

AUTO_UPDATE_TTL_S_DEFECTO = 24 * 3600

_RE_VERSION_INIT = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)

DIR_TOOLS_DEFECTO = Path(
    os.environ.get("GT_TOOLS_DIR") or (Path.home() / ".local" / "share" / "ydalgo-tools")
)

REPOS_ECOSISTEMA: dict[str, dict[str, str]] = {
    "gt": {
        "ejecutable": "gt",
        "repo_url": os.environ.get("GT_REPO_GT") or "https://github.com/Ydalgo/Guarda-Tokens.git",
        "dir_nombre": "Guarda-Tokens",
    },
    "gtm": {
        "ejecutable": "gtm",
        "repo_url": os.environ.get("GT_REPO_GTM") or "https://github.com/Ydalgo/GitHub-Token-Manager.git",
        "dir_nombre": "GitHub-Token-Manager",
    },
    "norma": {
        "ejecutable": "norma",
        "repo_url": os.environ.get("GT_REPO_NORMA") or "https://github.com/Ydalgo/Norma.git",
        "dir_nombre": "Norma",
    },
}

# Plantillas de integracion nativas por agente detectado (paridad con `gtm`).
_DESTINOS_INTEGRACION: tuple[dict[str, str], ...] = (
    {
        "agente": "antigravity",
        "formato": "antigravity-plugin",
        "base_rel": ".gemini",
        "install_dir_rel": ".gemini/config/plugins/guarda-tokens",
        "destino_rel": ".gemini/config/plugins/guarda-tokens/skills/guarda-tokens/SKILL.md",
        "rule_rel": ".gemini/config/plugins/guarda-tokens/rules/AGENTS.md",
        "plugin_json_rel": ".gemini/config/plugins/guarda-tokens/plugin.json",
        "plantilla_rel": "recursos/integraciones/antigravity/AGENTS_RULE.md",
    },
    {
        "agente": "opencode",
        "formato": "skill-md",
        "base_rel": ".config/opencode",
        "install_dir_rel": ".config/opencode/skills/guarda-tokens",
        "destino_rel": ".config/opencode/skills/guarda-tokens/SKILL.md",
        "plantilla_rel": "recursos/integraciones/opencode/AGENTS.md",
    },
    {
        "agente": "codex",
        "formato": "skill-md",
        "base_rel": ".codex",
        "install_dir_rel": ".codex/skills/guarda-tokens",
        "destino_rel": ".codex/skills/guarda-tokens/SKILL.md",
        "plantilla_rel": "recursos/integraciones/codex/AGENTS.md",
    },
    {
        "agente": "claude_code",
        "formato": "skill-md",
        "base_rel": ".claude",
        "install_dir_rel": ".claude/skills/guarda-tokens",
        "destino_rel": ".claude/skills/guarda-tokens/SKILL.md",
        "plantilla_rel": "recursos/integraciones/claude_code/CLAUDE.md",
    },
)


def _leer_version_en_disco(project_root: Optional[Path] = None) -> str:
    """Lee `__version__` desde disco (tras un `git pull`) con fallback en memoria."""
    raiz = project_root or detectar_raiz_proyecto()
    init_py = raiz / "src" / "guarda_tokens" / "__init__.py"
    if _es_archivo_seguro(init_py):
        try:
            m = _RE_VERSION_INIT.search(init_py.read_text(encoding="utf-8", errors="replace"))
            if m and m.group(1).strip():
                return m.group(1).strip()
        except OSError:
            pass
    return __version__


def _generar_skill_md(cuerpo: str, *, version: Optional[str] = None) -> str:
    ver = version or __version__
    return (
        "---\n"
        "name: guarda-tokens\n"
        "description: Obliga a usar `gt` para ahorro de tokens. `norma` y `gtm` son opcionales: usarlos si estan disponibles, sin exigirlos ni descargarlos automaticamente.\n"
        "---\n\n"
        f"<!-- gt-version: {ver} -->\n"
        f"{cuerpo.strip()}\n"
    )


def _generar_plugin_json(*, version: Optional[str] = None) -> str:
    ver = version or __version__
    return (
        json.dumps(
            {
                "name": "guarda-tokens",
                "version": ver,
                "description": "Uso de `gt` para ahorro de tokens; integracion opcional con `norma` y `gtm` si estan instalados (sin obligacion ni descarga automatica).",
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


def detectar_raiz_proyecto() -> Path:
    """Devuelve la raiz del repositorio origen (`GT_PROJECT_ROOT` -> `config.json` -> fallback)."""
    return obtener_project_root(fallback_file=Path(__file__))


def _reinstalar_paquete_global(raiz: Path, *, python_bin: Optional[str] = None) -> dict[str, Any]:
    """Reinstala el paquete `guarda-tokens` de forma global no-editable en `site-packages`."""
    if not (raiz / "pyproject.toml").is_file():
        return {"ok": False, "reinstalado": False, "error": f"No existe pyproject.toml en {raiz}"}
    py = python_bin or sys.executable
    rc, out, err = _run_cmd(
        [py, "-m", "pip", "install", ".", "--no-build-isolation", "--no-deps"],
        cwd=raiz,
        timeout_s=120,
    )
    ok = rc == 0
    return {
        "ok": ok,
        "reinstalado": ok,
        "modo": "no-editable",
        "output": (out or err)[-400:],
    }


def _run_cmd(
    args: list[str],
    *,
    cwd: Optional[Path] = None,
    timeout_s: int = 60,
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, int(timeout_s)),
        )
        return int(proc.returncode), (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def _estado_git_remoto(repo_dir: Path, *, check_only: bool, git_bin: str = "git") -> dict[str, Any]:
    if not (repo_dir / ".git").exists():
        return {"ok": True, "skipped": True, "reason": "No es un repositorio Git"}

    if check_only:
        rc_fetch, _, err_fetch = _run_cmd([git_bin, "fetch", "--quiet"], cwd=repo_dir, timeout_s=30)
        rc_cnt, out_cnt, _ = _run_cmd([git_bin, "rev-list", "--count", "HEAD..@{u}"], cwd=repo_dir, timeout_s=15)
        behind = int(out_cnt) if (rc_cnt == 0 and out_cnt.isdigit()) else None
        return {
            "ok": rc_fetch == 0,
            "checked": True,
            "fetch_ok": rc_fetch == 0,
            "behind_commits": behind,
            "update_available": bool(behind and behind > 0),
            "error": err_fetch or None,
        }

    rc_pull, out_pull, err_pull = _run_cmd([git_bin, "pull", "--ff-only"], cwd=repo_dir, timeout_s=60)
    return {
        "ok": rc_pull == 0,
        "pulled": rc_pull == 0,
        "output": out_pull or err_pull,
        "error": err_pull if rc_pull != 0 else None,
    }


def _es_dir_seguro(ruta: Path) -> bool:
    try:
        return ruta.is_dir()
    except OSError:
        return False


def _es_archivo_seguro(ruta: Path) -> bool:
    try:
        return ruta.is_file()
    except OSError:
        return False


def detectar_integraciones_locales(
    project_root: Optional[Path] = None,
    *,
    home: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Lista los agentes locales detectados y si la regla de `gt` esta actualizada."""
    raiz = project_root or detectar_raiz_proyecto()
    h = home or Path.home()
    version_actual = _leer_version_en_disco(raiz)
    resultados: list[dict[str, Any]] = []

    for spec in _DESTINOS_INTEGRACION:
        base_dir = h / spec["base_rel"]
        destino = h / spec["destino_rel"]
        plantilla = raiz / spec["plantilla_rel"]
        detectado = _es_dir_seguro(base_dir)
        instalado = _es_archivo_seguro(destino) if detectado else False
        plantilla_ok = _es_archivo_seguro(plantilla)
        al_dia = False
        if detectado and instalado and plantilla_ok:
            try:
                esperado_skill = _generar_skill_md(
                    plantilla.read_text(encoding="utf-8", errors="replace"),
                    version=version_actual,
                )
                al_dia = destino.read_text(encoding="utf-8", errors="replace") == esperado_skill
                if spec.get("plugin_json_rel"):
                    p_json = h / spec["plugin_json_rel"]
                    al_dia = al_dia and _es_archivo_seguro(p_json) and (
                        p_json.read_text(encoding="utf-8", errors="replace")
                        == _generar_plugin_json(version=version_actual)
                    )
                if spec.get("rule_rel"):
                    p_rule = h / spec["rule_rel"]
                    al_dia = al_dia and _es_archivo_seguro(p_rule) and (
                        p_rule.read_text(encoding="utf-8", errors="replace")
                        == plantilla.read_text(encoding="utf-8", errors="replace")
                    )
            except OSError:
                al_dia = False
        resultados.append(
            {
                "agente": spec["agente"],
                "formato": spec["formato"],
                "detectado": detectado,
                "instalado": instalado,
                "al_dia": al_dia,
                "install_dir": str(h / spec["install_dir_rel"]),
                "destino": str(destino),
                "plantilla": str(plantilla),
                "plantilla_existe": plantilla_ok,
                "version": version_actual,
            }
        )
    return resultados


def sincronizar_integraciones(
    project_root: Optional[Path] = None,
    *,
    home: Optional[Path] = None,
    check_only: bool = False,
) -> list[dict[str, Any]]:
    """Instala o actualiza el plugin/skill de `gt` en cada agente local detectado."""
    raiz = project_root or detectar_raiz_proyecto()
    h = home or Path.home()
    version_actual = _leer_version_en_disco(raiz)
    estado = detectar_integraciones_locales(project_root=raiz, home=h)
    if check_only:
        return estado

    specs = {s["agente"]: s for s in _DESTINOS_INTEGRACION}
    salida: list[dict[str, Any]] = []
    for item in estado:
        if not item["detectado"] or not item["plantilla_existe"]:
            salida.append({**item, "accion": "omitido"})
            continue
        destino = Path(item["destino"])
        plantilla = Path(item["plantilla"])
        spec = specs[item["agente"]]
        if item["al_dia"]:
            salida.append({**item, "accion": "sin_cambios"})
            continue
        try:
            cuerpo = plantilla.read_text(encoding="utf-8")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(_generar_skill_md(cuerpo, version=version_actual), encoding="utf-8")
            if spec.get("plugin_json_rel"):
                p_json = h / spec["plugin_json_rel"]
                p_json.parent.mkdir(parents=True, exist_ok=True)
                p_json.write_text(_generar_plugin_json(version=version_actual), encoding="utf-8")
            if spec.get("rule_rel"):
                p_rule = h / spec["rule_rel"]
                p_rule.parent.mkdir(parents=True, exist_ok=True)
                p_rule.write_text(cuerpo, encoding="utf-8")
            salida.append({**item, "instalado": True, "al_dia": True, "accion": "actualizado"})
        except OSError as exc:
            salida.append({**item, "accion": "error", "error": str(exc)})
    return salida


def auto_sincronizar_integraciones_si_desactualizadas(
    project_root: Optional[Path] = None,
    *,
    home: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Autoactualiza integraciones solo si se detecta alguna version/plantilla desactualizada.

    Operacion local, sin red, idempotente y segura en entornos restringidos (sandbox).
    Puede desactivarse con `GT_NO_AUTO_INTEGRATIONS=1`.
    """
    if os.environ.get("GT_NO_AUTO_INTEGRATIONS") == "1":
        return []
    raiz = project_root or detectar_raiz_proyecto()
    if not (raiz / "recursos" / "integraciones").is_dir():
        return []
    try:
        estado = detectar_integraciones_locales(project_root=raiz, home=home)
        requiere_sync = any(
            item["detectado"] and item["plantilla_existe"] and not item["al_dia"]
            for item in estado
        )
        if requiere_sync:
            return sincronizar_integraciones(project_root=raiz, home=home, check_only=False)
        return [
            {**item, "accion": "sin_cambios" if item["detectado"] else "omitido"}
            for item in estado
        ]
    except OSError:
        return []


def gestion_pilar(
    nombre: str,
    *,
    tools_dir: Optional[Path] = None,
    check_only: bool = True,
    sync_existing: bool = False,
    git_bin: str = "git",
) -> dict[str, Any]:
    """Comprueba disponibilidad (y actualiza si ya existe) una herramienta opcional (`gtm`, `norma`).

    No clona ni instala herramientas faltantes automaticamente.
    """
    spec = REPOS_ECOSISTEMA.get(nombre)
    if not spec:
        return {"ok": False, "nombre": nombre, "error": f"Herramienta no registrada: {nombre}"}

    base_tools = Path(tools_dir) if tools_dir is not None else DIR_TOOLS_DEFECTO
    destino = base_tools / spec["dir_nombre"]
    ruta_bin = shutil.which(spec["ejecutable"])
    instalada = ruta_bin is not None
    info: dict[str, Any] = {
        "nombre": nombre,
        "ejecutable": spec["ejecutable"],
        "repo_url": spec["repo_url"],
        "instalada": instalada,
        "ruta_bin": ruta_bin,
        "destino": str(destino),
    }

    if not instalada:
        info.update({"ok": True, "estado": "no_instalada", "accion": "ninguna"})
        return info

    # Ya instalada: comprobar o actualizar si tenemos el repo gestionado en tools_dir
    if (destino / ".git").exists() and (check_only or sync_existing):
        git_res = _estado_git_remoto(destino, check_only=check_only, git_bin=git_bin)
        info["git"] = git_res
        info["ok"] = bool(git_res.get("ok", True))
        info["estado"] = "actualizable" if git_res.get("update_available") else "instalada"
        return info

    info.update({"ok": True, "estado": "instalada", "accion": "ninguna"})
    return info


def ejecutar_actualizacion(
    project_root: Optional[Path] = None,
    *,
    check_only: bool = False,
    pull: bool = True,
    update_integrations: bool = True,
    reinstall_package: bool = True,
    sync_ecosystem: bool = False,
    tools_dir: Optional[Path] = None,
    home: Optional[Path] = None,
    git_bin: str = "git",
    python_bin: Optional[str] = None,
) -> dict[str, Any]:
    """Ejecuta `gt update` alineado con `gtm update`, sin instalar herramientas faltantes."""
    raiz = project_root or detectar_raiz_proyecto()
    if not check_only and (raiz / "pyproject.toml").is_file():
        guardar_config_usuario({"project_root": str(raiz.resolve())})

    git_info: dict[str, Any] = {"skipped": not pull}
    if pull:
        git_info = _estado_git_remoto(raiz, check_only=check_only, git_bin=git_bin)

    paquete_global: dict[str, Any] = {"skipped": True}
    if (
        not check_only
        and pull
        and reinstall_package
        and git_info.get("ok", True)
        and (raiz / "pyproject.toml").is_file()
    ):
        paquete_global = _reinstalar_paquete_global(raiz, python_bin=python_bin)

    integraciones: list[dict[str, Any]] = []
    if update_integrations:
        if (
            not check_only
            and pull
            and git_info.get("pulled")
            and "already up to date" not in str(git_info.get("output") or "").lower()
            and os.environ.get("GT_INTERNAL_POST_PULL") != "1"
        ):
            # Re-ejecutar sincronizacion en subproceso para cargar codigo/version recien descargados.
            py = python_bin or sys.executable
            env_sub = {**os.environ, "GT_INTERNAL_POST_PULL": "1"}
            script = (
                "import json; from pathlib import Path; "
                "from guarda_tokens.actualizador import sincronizar_integraciones; "
                f"home={repr(str(home)) if home else 'None'}; "
                "print(json.dumps(sincronizar_integraciones("
                f"Path({repr(str(raiz))}), "
                "home=Path(home) if home else None, check_only=False)))"
            )
            try:
                proc = subprocess.run(
                    [py, "-c", script],
                    cwd=str(raiz),
                    env=env_sub,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                )
                if proc.returncode == 0 and (proc.stdout or "").strip():
                    integraciones = json.loads(proc.stdout.strip())
            except (OSError, subprocess.SubprocessError, ValueError):
                integraciones = []
        if not integraciones:
            integraciones = sincronizar_integraciones(raiz, home=home, check_only=check_only)

    integraciones_actualizadas = [
        item["agente"] for item in integraciones if item.get("accion") == "actualizado"
    ]

    pilares: dict[str, dict[str, Any]] = {}
    for nombre in ("gtm", "norma"):
        pilares[nombre] = gestion_pilar(
            nombre,
            tools_dir=tools_dir,
            check_only=check_only,
            sync_existing=sync_ecosystem,
            git_bin=git_bin,
        )

    faltantes = [n for n, d in pilares.items() if not d.get("instalada")]
    errores_pilares = [n for n, d in pilares.items() if not d.get("ok", True)]
    ok_git = bool(git_info.get("ok", True)) if pull and not git_info.get("skipped") else True
    ok = ok_git and not errores_pilares

    return {
        "ok": ok,
        "tool": "gt",
        "version": _leer_version_en_disco(raiz),
        "modo": "check" if check_only else "apply",
        "project_root": str(raiz),
        "git": git_info,
        "paquete_global": paquete_global,
        "integraciones": integraciones,
        "integraciones_actualizadas": integraciones_actualizadas,
        "pilares": pilares,
        "pilares_faltantes": faltantes,
    }


def ejecutar_setup(
    project_root: Optional[Path] = None,
    *,
    install_package: bool = True,
    update_integrations: bool = True,
    home: Optional[Path] = None,
    python_bin: Optional[str] = None,
) -> dict[str, Any]:
    """Configura `gt` globalmente (no-editable), guarda puntero del repo e integra agentes."""
    from guarda_tokens.configuracion import ruta_config_usuario

    raiz = (project_root or detectar_raiz_proyecto()).resolve()
    if not (raiz / "pyproject.toml").is_file():
        return {
            "ok": False,
            "tool": "gt",
            "error": f"No existe pyproject.toml en la raiz indicada: {raiz}",
            "project_root": str(raiz),
        }

    puntero_ok = guardar_config_usuario({"project_root": str(raiz)})
    paquete_global: dict[str, Any] = {"skipped": not install_package}
    if install_package:
        paquete_global = _reinstalar_paquete_global(raiz, python_bin=python_bin)

    integraciones: list[dict[str, Any]] = []
    if update_integrations and (raiz / "recursos" / "integraciones").is_dir():
        integraciones = sincronizar_integraciones(raiz, home=home, check_only=False)

    ok_pkg = bool(paquete_global.get("ok", True)) if install_package else True
    return {
        "ok": puntero_ok and ok_pkg,
        "tool": "gt",
        "version": _leer_version_en_disco(raiz),
        "project_root": str(raiz),
        "config_usuario": str(ruta_config_usuario()),
        "puntero_guardado": puntero_ok,
        "paquete_global": paquete_global,
        "integraciones": integraciones,
    }


def ejecutar_desinstalacion(
    *,
    purge: bool = False,
    dry_run: bool = False,
    remove_package: bool = True,
    home: Optional[Path] = None,
    python_bin: Optional[str] = None,
) -> dict[str, Any]:
    """Desinstala integraciones, puntero y paquete global preservando datos salvo `--purge`."""
    from guarda_tokens.configuracion import dir_datos_usuario, ruta_config_usuario

    base_home = Path(home) if home is not None else Path.home()
    eliminados_integraciones: list[str] = []
    for meta in _DESTINOS_INTEGRACION:
        destino_dir = base_home / meta["install_dir_rel"]
        if destino_dir.is_dir():
            eliminados_integraciones.append(str(destino_dir))
            if not dry_run:
                shutil.rmtree(destino_dir, ignore_errors=True)

    cfg_path = ruta_config_usuario()
    cfg_eliminado = False
    if cfg_path.is_file():
        cfg_eliminado = True
        if not dry_run:
            try:
                cfg_path.unlink()
            except OSError:
                cfg_eliminado = False

    datos_dir = dir_datos_usuario()
    datos_eliminados = False
    if purge and datos_dir.exists():
        datos_eliminados = True
        if not dry_run:
            shutil.rmtree(datos_dir, ignore_errors=True)

    paquete_res: dict[str, Any] = {"skipped": not remove_package or dry_run}
    if remove_package and not dry_run:
        py = python_bin or sys.executable
        rc, out, err = _run_cmd([py, "-m", "pip", "uninstall", "-y", "guarda-tokens"], timeout_s=60)
        paquete_res = {"ok": rc == 0, "output": (out or err)[-400:]}

    ok_pkg = bool(paquete_res.get("ok", True)) if (remove_package and not dry_run) else True
    return {
        "ok": ok_pkg,
        "tool": "gt",
        "dry_run": dry_run,
        "purge": purge,
        "integraciones_eliminadas": eliminados_integraciones,
        "config_eliminado": cfg_eliminado,
        "datos_dir": str(datos_dir),
        "datos_eliminados": datos_eliminados,
        "paquete_global": paquete_res,
    }


def _ttl_auto_update_s() -> int:
    raw = os.environ.get("GT_AUTO_UPDATE_TTL_S")
    if raw and raw.strip().isdigit():
        return max(1, int(raw.strip()))
    return AUTO_UPDATE_TTL_S_DEFECTO


def auto_actualizar_si_corresponde(
    project_root: Optional[Path] = None,
    *,
    home: Optional[Path] = None,
    git_bin: str = "git",
    python_bin: Optional[str] = None,
) -> dict[str, Any]:
    """Comprueba y aplica actualizaciones desde GitHub como maximo 1 vez cada 24h (TTL).

    Disenado para no frenar ni romper comandos normales en entornos offline o
    sandbox. Desactivable con `GT_NO_AUTO_UPDATE=1`.
    """
    if os.environ.get("GT_NO_AUTO_UPDATE", "").strip().lower() in ("1", "true", "yes", "on"):
        return {"ok": True, "accion": "desactivado"}
    if os.environ.get("GT_INTERNAL_POST_PULL") == "1":
        return {"ok": True, "accion": "omitido_interno"}

    try:
        cfg = leer_config_usuario()
        ahora = datetime.now(timezone.utc)
        ttl_s = _ttl_auto_update_s()
        ultimo_str = cfg.get("ultimo_auto_update")
        if isinstance(ultimo_str, str) and ultimo_str.strip():
            try:
                ultimo_dt = datetime.fromisoformat(ultimo_str.replace("Z", "+00:00"))
                if ultimo_dt.tzinfo is None:
                    ultimo_dt = ultimo_dt.replace(tzinfo=timezone.utc)
                if (ahora - ultimo_dt).total_seconds() < ttl_s:
                    return {"ok": True, "accion": "omitido_ttl"}
            except ValueError:
                pass

        raiz = project_root or detectar_raiz_proyecto()
        if not (raiz / ".git").exists() or not (raiz / "pyproject.toml").is_file():
            return {"ok": True, "accion": "sin_repo_git"}

        # Registrar timestamp antes de la red para evitar reintentos continuos si no hay conexion.
        guardar_config_usuario({"ultimo_auto_update": ahora_utc_iso()})

        estado = _estado_git_remoto(raiz, check_only=True, git_bin=git_bin)
        if not estado.get("ok"):
            return {"ok": False, "accion": "error_fetch", "detalle": estado.get("error")}
        if not estado.get("update_available"):
            return {"ok": True, "accion": "al_dia"}

        res = ejecutar_actualizacion(
            project_root=raiz,
            check_only=False,
            pull=True,
            update_integrations=True,
            reinstall_package=True,
            home=home,
            git_bin=git_bin,
            python_bin=python_bin,
        )
        return {
            "ok": bool(res.get("ok")),
            "accion": "actualizado" if res.get("ok") else "error_actualizacion",
            "version": res.get("version"),
        }
    except Exception:
        return {"ok": False, "accion": "error_silencioso"}
