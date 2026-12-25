# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Ingesta local e idempotente de todo el crudo a `datos/almacen_crudo.db`.

Reutiliza el catalogo de `escanear_agentes_locales.py` y almacena todos los
archivos `.jsonl`, `.json`, `.log`, `.db`, `.sqlite` y `.sqlite3` de los agentes
detectados en modo solo lectura sobre los origenes.

La base de datos `datos/almacen_crudo.db` esta ignorada en `.gitignore` y nunca
debe subirse a GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ_PROYECTO / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from escanear_agentes_locales import DIR_EXCLUIR, EXTENSIONES_INTERES, _catalogo_agentes
from guarda_tokens.almacen_crudo import (
    MAX_BYTES_DEFECTO,
    MAX_FILAS_TABLA_DEFECTO,
    RUTA_ALMACEN_DEFECTO,
    ingestar_archivo,
    inicializar_almacen_crudo,
    resumen_almacen_crudo,
)
from guarda_tokens.configuracion import ahora_utc_iso


def _iterar_archivos_agente(rutas: list[Path]) -> list[Path]:
    vistos: set[str] = set()
    salida: list[Path] = []
    for base in rutas:
        try:
            if not base.is_dir():
                continue
        except (PermissionError, OSError):
            continue
        try:
            for raiz, dirs, archivos in os.walk(base):
                dirs[:] = [d for d in dirs if d.lower() not in DIR_EXCLUIR]
                for nombre in archivos:
                    ext = Path(nombre).suffix.lower()
                    if ext not in EXTENSIONES_INTERES:
                        continue
                    fp = Path(raiz) / nombre
                    clave = str(fp.resolve()).lower() if fp.exists() else str(fp).lower()
                    if clave in vistos:
                        continue
                    vistos.add(clave)
                    salida.append(fp)
        except (PermissionError, OSError):
            continue
    return sorted(salida)


def ejecutar_ingesta(
    ruta_db: Path = RUTA_ALMACEN_DEFECTO,
    agentes: list[str] | None = None,
    incluir_comet: bool = False,
    max_mb: int = 150,
    max_filas_tabla: int = MAX_FILAS_TABLA_DEFECTO,
    excluir_sensibles: bool = False,
) -> dict[str, Any]:
    catalogo = _catalogo_agentes()
    if agentes:
        objetivos = [a for a in agentes if a in catalogo]
    else:
        objetivos = [a for a in catalogo if incluir_comet or a != "comet"]

    db_path = Path(ruta_db)
    if not db_path.is_absolute():
        db_path = RAIZ_PROYECTO / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    inicializar_almacen_crudo(conn)
    inicio = ahora_utc_iso()
    cur_c = conn.execute(
        "INSERT INTO corridas_ingesta (inicio_utc, agentes_objetivo) VALUES (?, ?);",
        (inicio, ", ".join(objetivos)),
    )
    corrida_id = int(cur_c.lastrowid or 0)

    ev_tot = proc_tot = ins_tot = dup_tot = err_tot = 0
    max_bytes = int(max_mb) * 1024 * 1024

    for agente in objetivos:
        archivos = _iterar_archivos_agente(catalogo[agente])
        for fp in archivos:
            ev_tot += 1
            res = ingestar_archivo(
                conn,
                agente=agente,
                ruta=fp,
                max_bytes=max_bytes,
                max_filas_tabla=max_filas_tabla,
                excluir_sensibles=excluir_sensibles,
            )
            if not res.get("ok"):
                err_tot += 1
            elif not res.get("sin_cambios") and not res.get("omitido"):
                proc_tot += 1
            ins_tot += int(res.get("insertados", 0))
            dup_tot += int(res.get("duplicados", 0))
            if ev_tot % 50 == 0:
                conn.commit()

    fin = ahora_utc_iso()
    conn.execute(
        """
        UPDATE corridas_ingesta
        SET fin_utc=?, archivos_evaluados=?, archivos_procesados=?,
            registros_insertados=?, registros_duplicados=?, errores=?
        WHERE id=?;
        """,
        (fin, ev_tot, proc_tot, ins_tot, dup_tot, err_tot, corrida_id),
    )
    conn.commit()
    conn.close()

    resumen = resumen_almacen_crudo(db_path)
    resumen.update(
        {
            "archivos_evaluados": ev_tot,
            "archivos_procesados": proc_tot,
            "registros_insertados": ins_tot,
            "registros_duplicados": dup_tot,
            "errores": err_tot,
        }
    )
    return resumen


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ingesta local de todo el crudo de agentes en datos/almacen_crudo.db (ignorado en Git)."
    )
    parser.add_argument("--db-path", default=str(RUTA_ALMACEN_DEFECTO))
    parser.add_argument("--agent", action="append", dest="agentes", default=None)
    parser.add_argument("--incluir-comet", action="store_true")
    parser.add_argument("--excluir-sensibles", action="store_true")
    parser.add_argument("--max-mb", type=int, default=MAX_BYTES_DEFECTO // (1024 * 1024))
    parser.add_argument("--max-filas-tabla", type=int, default=MAX_FILAS_TABLA_DEFECTO)
    args = parser.parse_args()

    res = ejecutar_ingesta(
        ruta_db=Path(args.db_path),
        agentes=args.agentes,
        incluir_comet=args.incluir_comet,
        max_mb=args.max_mb,
        max_filas_tabla=args.max_filas_tabla,
        excluir_sensibles=args.excluir_sensibles,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
