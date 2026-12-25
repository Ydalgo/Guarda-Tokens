# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""CLI oficial `gt` de Guarda Tokens."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Optional

from guarda_tokens import __version__
from guarda_tokens.actualizador import (
    auto_actualizar_si_corresponde,
    auto_sincronizar_integraciones_si_desactualizadas,
    ejecutar_actualizacion,
    ejecutar_desinstalacion,
    ejecutar_setup,
)
from guarda_tokens.adaptadores import listar_adaptadores
from guarda_tokens.api import iniciar_servidor_api, obtener_url_api_activa
from guarda_tokens.arbol_motor import MotorArbolHibrido, listar_arbol_compacto
from guarda_tokens.auditor import generar_informe_compacto, indexar_transcripts
from guarda_tokens.configuracion import API_HOST_DEFECTO, API_PORT_DEFECTO
from guarda_tokens.dependencias import verificar_dependencias
from guarda_tokens.ecosistema import (
    diagnosticar_ecosistema,
    envolver_salida,
    obtener_version_info,
)
from guarda_tokens.estadisticas import (
    bytes_json_salida,
    estimar_baseline_archivo,
    registrar_evento_ahorro,
    reiniciar_estadisticas,
    resumen_estadisticas,
)
from guarda_tokens.jobs import GestorJobs
from guarda_tokens.json_reparador import reparar_json
from guarda_tokens.herramientas_ahorro import (
    buscar_json,
    consulta_sqlite_compacta,
    mapa_simbolos,
    resumen_log,
    verificar_rapido,
)


def main(argv: Optional[list[str]] = None) -> int:
    # Evita UnicodeEncodeError en consolas Windows cp1252 (p. ej. emojis en archivos leidos).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(
        prog="gt",
        description="Guarda Tokens: auditor SQLite, CLI compacto y API JSON local para ahorrar tokens.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emite JSON compacto en 1 linea (activo por defecto; se mantiene por compatibilidad).",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Emite JSON indentado para lectura humana.",
    )
    parser.add_argument(
        "--envelope",
        action="store_true",
        help="Envuelve la salida en el contrato unificado gt/v1 (compatible con gtm/v1).",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sym = sub.add_parser("symbols", help="Mapa AST/regex compacto de simbolos y lineas (con cache ETag).")
    p_sym.add_argument("path")
    p_sym.add_argument("--etag", default=None)
    p_sym.add_argument("--fresh", action="store_true", help="Ignora la cache ETag persistente.")

    p_search = sub.add_parser("search", help="Busqueda rapida con salida JSON compacta.")
    p_search.add_argument("dir")
    p_search.add_argument("pattern")
    p_search.add_argument("--limit", type=int, default=25)
    p_search.add_argument("--ext", action="append", default=None)
    p_search.add_argument("--group", action="store_true", help="Agrupa coincidencias por archivo para ahorrar tokens.")

    p_log = sub.add_parser("log", help="Resumen compacto de un archivo de log.")
    p_log.add_argument("path")
    p_log.add_argument("--lines", type=int, default=25)

    p_ver = sub.add_parser("verify", help="Ejecuta py_compile / node --check / unittest y devuelve resumen JSON.")
    p_ver.add_argument("--py", action="append", default=None)
    p_ver.add_argument("--js", action="append", default=None)
    p_ver.add_argument("--unittest-dir", default=None)
    p_ver.add_argument("--unittest-pattern", default=None)
    p_ver.add_argument("--python-bin", default=None)
    p_ver.add_argument("--pythonpath", action="append", default=None, help="Ruta extra para PYTHONPATH en unittest.")

    p_sql = sub.add_parser("sql", help="Consulta SELECT de solo lectura con salida JSON compacta.")
    p_sql.add_argument("db_path")
    p_sql.add_argument("query")
    p_sql.add_argument("--limit", type=int, default=20)

    p_aud = sub.add_parser("audit", help="Indexa transcripts locales en SQLite con tokens reales.")
    p_aud.add_argument("--brain-dir", default=None)
    p_aud.add_argument("--db-path", default=None)
    p_aud.add_argument("--project", default=None)
    p_aud.add_argument(
        "--source",
        default="antigravity",
        choices=["antigravity", "opencode", "claude_code"],
        help="Adaptador de origen de sesiones locales.",
    )
    p_aud.add_argument(
        "--privacy-strict",
        action="store_true",
        help="No guarda prompt_texto, comando_o_ruta ni resumen; usa hashes locales.",
    )
    p_aud.add_argument(
        "--salt",
        default=None,
        help="Sal opcional para hashes locales en modo estricto.",
    )
    p_aud.add_argument(
        "--list-sources",
        action="store_true",
        help="Lista los adaptadores registrados y su estado de implementacion.",
    )

    p_rep = sub.add_parser("report", help="Muestra informe compacto de fugas de tokens desde SQLite.")
    p_rep.add_argument("--db-path", default=None)
    p_rep.add_argument("--limit", type=int, default=12)

    p_srv = sub.add_parser("serve", help="Inicia la API HTTP JSON local de Guarda Tokens.")
    p_srv.add_argument("--host", default=API_HOST_DEFECTO)
    p_srv.add_argument("--port", type=int, default=API_PORT_DEFECTO)
    p_srv.add_argument(
        "--no-port-fallback",
        action="store_true",
        help="Falla si el puerto indicado esta ocupado en vez de elegir otro libre.",
    )
    p_srv.add_argument(
        "--runtime-file",
        default=None,
        help="Ruta del archivo runtime.json donde publicar la URL activa.",
    )

    p_url = sub.add_parser(
        "api-url",
        help="Resuelve la URL activa de la API HTTP local (GT_API_URL -> runtime.json -> defecto).",
    )
    p_url.add_argument("--runtime-file", default=None)

    p_fmt = sub.add_parser("format-json", help="Repara y valida JSON casi valido de forma determinista.")
    p_fmt.add_argument("texto")

    p_node = sub.add_parser("node", help="Ejecuta un nodo del arbol hibrido de Guarda Tokens.")
    p_node.add_argument("nodo")
    p_node.add_argument("payload", nargs="?", default="{}")

    p_read = sub.add_parser("read", help="Lee un rango o simbolo concreto de archivo con soporte de cache ETag.")
    p_read.add_argument("path")
    p_read.add_argument("--start", type=int, default=1)
    p_read.add_argument("--end", type=int, default=200)
    p_read.add_argument("--etag", default=None)
    p_read.add_argument("--symbol", default=None, help="Lee solo el rango de esa clase/funcion en 1 llamada.")
    p_read.add_argument("--fresh", action="store_true", help="Ignora la cache ETag persistente y devuelve el contenido.")

    p_batch = sub.add_parser(
        "read-batch",
        help="Lee multiples archivos/rangos/simbolos en 1 llamada (ruta, ruta:L1-L2 o ruta#simbolo).",
    )
    p_batch.add_argument("specs", nargs="+")
    p_batch.add_argument("--fresh", action="store_true", help="Ignora la cache ETag persistente.")

    p_tree = sub.add_parser("tree", help="Arbol compacto de archivos omitiendo ruido.")
    p_tree.add_argument("dir", nargs="?", default=".")
    p_tree.add_argument("--depth", type=int, default=3)
    p_tree.add_argument("--limit", type=int, default=80)

    p_inbox = sub.add_parser("job-inbox", help="Recoge notificaciones consolidadas de jobs terminados.")
    p_inbox.add_argument("--conversation-id", default=None)
    p_inbox.add_argument("--clean", action="store_true")

    p_stats = sub.add_parser(
        "stats",
        help="Muestra estadisticas persistentes en SQLite de tokens ahorrados por `gt`.",
    )
    p_stats.add_argument("--db-path", default=None, help="Ruta opcional de la BD SQLite de estadisticas.")
    p_stats.add_argument("--days", type=int, default=None, help="Filtra los ultimos N dias.")
    p_stats.add_argument("--op", default=None, help="Filtra por operacion (p. ej. fs.read, code.symbols).")
    p_stats.add_argument("--recent", type=int, default=0, help="Incluye los ultimos N eventos registrados.")
    p_stats.add_argument("--reset", action="store_true", help="Elimina los eventos de la BD de estadisticas.")

    sub.add_parser("deps", help="Verifica el registro canonico de dependencias.")
    sub.add_parser("version", help="Muestra version de gt y disponibilidad del ecosistema.")
    sub.add_parser("doctor", help="Diagnostica salud local de gt y conexion con gtm, norma y node.")

    p_setup = sub.add_parser(
        "setup",
        help="Instala gt globalmente (no-editable), guarda puntero del repo e integra agentes locales.",
    )
    p_setup.add_argument("--project-root", default=None, help="Ruta opcional del repositorio clonado.")
    p_setup.add_argument("--no-install", action="store_true", help="Omite la reinstalacion pip global.")
    p_setup.add_argument("--no-integrations", action="store_true", help="Omite sincronizar integraciones.")

    p_uninst = sub.add_parser(
        "uninstall",
        help="Desinstala integraciones, puntero y paquete global preservando datos salvo --purge.",
    )
    p_uninst.add_argument("--purge", action="store_true", help="Elimina tambien la carpeta de datos/estadisticas.")
    p_uninst.add_argument("--dry-run", action="store_true", help="Simula la desinstalacion sin borrar nada.")
    p_uninst.add_argument("--keep-package", action="store_true", help="Conserva el paquete pip instalado.")

    p_upd = sub.add_parser(
        "update",
        help="Comprueba o actualiza gt desde GitHub e integra agentes locales.",
    )
    p_upd.add_argument(
        "--check",
        action="store_true",
        help="Solo comprueba estado sin modificar repos, paquetes ni integraciones.",
    )
    p_upd.add_argument("--no-pull", action="store_true", help="Omite git pull sobre el repositorio de gt.")
    p_upd.add_argument(
        "--no-reinstall",
        action="store_true",
        help="Omite la reinstalacion del wheel global no-editable tras actualizar.",
    )
    p_upd.add_argument(
        "--no-integrations",
        action="store_true",
        help="Omite la sincronizacion de reglas en agentes locales.",
    )
    p_upd.add_argument(
        "--sync-ecosystem",
        action="store_true",
        help="Actualiza tambien herramientas opcionales ya clonadas en el directorio de herramientas.",
    )
    p_upd.add_argument(
        "--tools-dir",
        default=None,
        help="Directorio base para buscar herramientas opcionales ya clonadas (o GT_TOOLS_DIR).",
    )

    args = parser.parse_args(argv)
    t0 = time.perf_counter()
    if args.cmd == "symbols":
        res = MotorArbolHibrido().ejecutar(
            "code.symbols",
            {"path": args.path, "etag": args.etag, "fresh": args.fresh},
            origen="cli",
        )
    elif args.cmd == "search":
        metricas_s: dict[str, Any] = {}
        res = buscar_json(
            args.dir,
            args.pattern,
            limite=args.limit,
            extensiones=args.ext,
            agrupado=args.group,
            metricas=metricas_s,
        )
        registrar_evento_ahorro(
            "code.search",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=bytes_json_salida(res),
            bytes_baseline=metricas_s.get("bytes_baseline"),
            tipo_medicion=str(metricas_s.get("tipo_medicion") or "solo_salida"),
        )
    elif args.cmd == "log":
        res = resumen_log(args.path, lineas=args.lines)
        b_sal = bytes_json_salida(res)
        b_base, tipo_med, obj_hash = estimar_baseline_archivo("log.summary", args.path, b_sal)
        registrar_evento_ahorro(
            "log.summary",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=b_sal,
            bytes_baseline=b_base,
            tipo_medicion=tipo_med,
            objetivo_hash=obj_hash,
        )
    elif args.cmd == "verify":
        metricas: dict[str, Any] = {}
        res = verificar_rapido(
            archivos_py=args.py,
            archivos_js=args.js,
            unittest_dir=args.unittest_dir,
            unittest_pattern=args.unittest_pattern,
            python_bin=args.python_bin,
            pythonpath=args.pythonpath,
            metricas=metricas,
        )
        registrar_evento_ahorro(
            "test.verify",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=bytes_json_salida(res),
            bytes_baseline=metricas.get("bytes_baseline"),
            tipo_medicion=str(metricas.get("tipo_medicion") or "solo_salida"),
        )
    elif args.cmd == "sql":
        res = consulta_sqlite_compacta(args.db_path, args.query, limite=args.limit)
        registrar_evento_ahorro(
            "data.sql",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=bytes_json_salida(res),
        )
    elif args.cmd == "audit":
        if args.list_sources:
            res = {"ok": True, "adaptadores": listar_adaptadores()}
        else:
            try:
                res = indexar_transcripts(
                    dir_brain=args.brain_dir,
                    ruta_db=args.db_path,
                    filtro_proyecto=args.project,
                    privacy_strict=args.privacy_strict,
                    origen=args.source,
                    sal_privacidad=args.salt,
                )
            except (NotImplementedError, ValueError) as exc:
                res = {"ok": False, "error": str(exc)}
    elif args.cmd == "report":
        res = generar_informe_compacto(args.db_path, limite=args.limit)
    elif args.cmd == "stats":
        if args.reset:
            res = reiniciar_estadisticas(args.db_path)
        else:
            res = resumen_estadisticas(
                args.db_path,
                dias=args.days,
                operacion=args.op,
                limite_recientes=args.recent,
            )
    elif args.cmd == "format-json":
        res = reparar_json(args.texto)
        registrar_evento_ahorro(
            "format-json",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=bytes_json_salida(res),
        )
    elif args.cmd == "node":
        res = MotorArbolHibrido().ejecutar(args.nodo, args.payload, origen="cli")
    elif args.cmd == "read":
        res = MotorArbolHibrido().ejecutar(
            "fs.read",
            {
                "path": args.path,
                "start": args.start,
                "end": args.end,
                "etag": args.etag,
                "symbol": args.symbol,
                "fresh": args.fresh,
            },
            origen="cli",
        )
    elif args.cmd == "read-batch":
        res = MotorArbolHibrido().ejecutar(
            "fs.read_batch",
            {"items": args.specs, "fresh": args.fresh},
            origen="cli",
        )
    elif args.cmd == "tree":
        metricas_t: dict[str, Any] = {}
        res = listar_arbol_compacto(
            args.dir, max_depth=args.depth, limite=args.limit, metricas=metricas_t
        )
        registrar_evento_ahorro(
            "fs.tree",
            origen="cli",
            ok=bool(res.get("ok", True)),
            duracion_ms=int((time.perf_counter() - t0) * 1000),
            bytes_salida=bytes_json_salida(res),
            bytes_baseline=metricas_t.get("bytes_baseline"),
            tipo_medicion=str(metricas_t.get("tipo_medicion") or "solo_salida"),
        )
    elif args.cmd == "job-inbox":
        res = GestorJobs().recoger_bandeja(conversation_id=args.conversation_id, limpiar=args.clean)
    elif args.cmd == "deps":
        res = verificar_dependencias()
    elif args.cmd == "version":
        res = obtener_version_info()
    elif args.cmd == "doctor":
        res = diagnosticar_ecosistema()
    elif args.cmd == "setup":
        res = ejecutar_setup(
            project_root=Path(args.project_root) if args.project_root else None,
            install_package=not args.no_install,
            update_integrations=not args.no_integrations,
        )
    elif args.cmd == "uninstall":
        res = ejecutar_desinstalacion(
            purge=args.purge,
            dry_run=args.dry_run,
            remove_package=not args.keep_package,
        )
    elif args.cmd == "update":
        res = ejecutar_actualizacion(
            check_only=args.check,
            pull=not args.no_pull,
            update_integrations=not args.no_integrations,
            reinstall_package=not args.no_reinstall,
            sync_ecosystem=args.sync_ecosystem,
            tools_dir=args.tools_dir,
        )
    elif args.cmd == "api-url":
        res = obtener_url_api_activa(ruta_runtime=args.runtime_file)
    elif args.cmd == "serve":
        auto_sincronizar_integraciones_si_desactualizadas()
        iniciar_servidor_api(
            host=args.host,
            port=args.port,
            fallback_puerto=not args.no_port_fallback,
            ruta_runtime=args.runtime_file,
        )
        return 0
    else:
        return 1

    if args.cmd not in ("setup", "update", "uninstall", "version", "doctor"):
        auto_sincronizar_integraciones_si_desactualizadas()
        auto_actualizar_si_corresponde()

    ok = bool(res.get("ok", True))
    salida = envolver_salida(res, comando=args.cmd, version=__version__) if args.envelope else res
    if args.pretty and not args.compact:
        print(json.dumps(salida, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(salida, ensure_ascii=False, separators=(",", ":")))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
