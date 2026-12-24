# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""CLI oficial `gt` de Guarda Tokens."""

from __future__ import annotations

import argparse
import json
from typing import Optional

from guarda_tokens.api import iniciar_servidor_api
from guarda_tokens.auditor import generar_informe_compacto, indexar_transcripts
from guarda_tokens.herramientas_ahorro import (
    buscar_json,
    consulta_sqlite_compacta,
    mapa_simbolos,
    resumen_log,
    verificar_rapido,
)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gt",
        description="Guarda Tokens: auditor SQLite, CLI compacto y API JSON local para ahorrar tokens.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sym = sub.add_parser("symbols", help="Mapa AST/regex compacto de simbolos y lineas.")
    p_sym.add_argument("path")

    p_search = sub.add_parser("search", help="Busqueda rapida con salida JSON compacta.")
    p_search.add_argument("dir")
    p_search.add_argument("pattern")
    p_search.add_argument("--limit", type=int, default=25)
    p_search.add_argument("--ext", action="append", default=None)

    p_log = sub.add_parser("log", help="Resumen compacto de un archivo de log.")
    p_log.add_argument("path")
    p_log.add_argument("--lines", type=int, default=25)

    p_ver = sub.add_parser("verify", help="Ejecuta py_compile / node --check / unittest y devuelve resumen JSON.")
    p_ver.add_argument("--py", action="append", default=None)
    p_ver.add_argument("--js", action="append", default=None)
    p_ver.add_argument("--unittest-dir", default=None)
    p_ver.add_argument("--unittest-pattern", default=None)
    p_ver.add_argument("--python-bin", default=None)

    p_sql = sub.add_parser("sql", help="Consulta SELECT de solo lectura con salida JSON compacta.")
    p_sql.add_argument("db_path")
    p_sql.add_argument("query")
    p_sql.add_argument("--limit", type=int, default=20)

    p_aud = sub.add_parser("audit", help="Indexa transcripts locales en SQLite con tokens reales.")
    p_aud.add_argument("--brain-dir", default=None)
    p_aud.add_argument("--db-path", default=None)
    p_aud.add_argument("--project", default=None)

    p_rep = sub.add_parser("report", help="Muestra informe compacto de fugas de tokens desde SQLite.")
    p_rep.add_argument("--db-path", default=None)
    p_rep.add_argument("--limit", type=int, default=12)

    p_srv = sub.add_parser("serve", help="Inicia la API HTTP JSON local de Guarda Tokens.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8787)

    args = parser.parse_args(argv)
    if args.cmd == "symbols":
        res = mapa_simbolos(args.path)
    elif args.cmd == "search":
        res = buscar_json(args.dir, args.pattern, limite=args.limit, extensiones=args.ext)
    elif args.cmd == "log":
        res = resumen_log(args.path, lineas=args.lines)
    elif args.cmd == "verify":
        res = verificar_rapido(
            archivos_py=args.py,
            archivos_js=args.js,
            unittest_dir=args.unittest_dir,
            unittest_pattern=args.unittest_pattern,
            python_bin=args.python_bin,
        )
    elif args.cmd == "sql":
        res = consulta_sqlite_compacta(args.db_path, args.query, limite=args.limit)
    elif args.cmd == "audit":
        res = indexar_transcripts(dir_brain=args.brain_dir, ruta_db=args.db_path, filtro_proyecto=args.project)
    elif args.cmd == "report":
        res = generar_informe_compacto(args.db_path, limite=args.limit)
    elif args.cmd == "serve":
        iniciar_servidor_api(host=args.host, port=args.port)
        return 0
    else:
        return 1

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
