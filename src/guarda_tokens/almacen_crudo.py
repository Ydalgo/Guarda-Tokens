# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Almacen SQLite crudo multi-agente (`datos/almacen_crudo.db`).

Disenado bajo el principio "guardar todo el crudo en local y decidir despues
que agregar o anonimizar". Conserva el payload original completo (`payload_crudo`),
el esquema DDL de bases de datos SQLite externas (`esquemas_sqlite`) y el registro
de cada archivo ingerido (`fuentes_archivo`) de forma idempotente (SHA-256).

Las bases de datos externas se abren SIEMPRE en modo solo lectura (`?mode=ro`).
`datos/` y `*.db` estan ignorados en `.gitignore` y nunca deben subirse a GitHub.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from guarda_tokens.configuracion import (
    MAX_BYTES_ARCHIVO_DEFECTO as MAX_BYTES_DEFECTO,
    MAX_FILAS_TABLA_DEFECTO,
    RUTA_ALMACEN_CRUDO as RUTA_ALMACEN_DEFECTO,
    TABLAS_SENSIBLES_DEFECTO,
    abrir_sqlite_ro,
    ahora_utc_iso as _ahora_utc,
    sha256_archivo as _sha256_archivo,
    sha256_texto as _sha256_texto,
)


def inicializar_almacen_crudo(conn: sqlite3.Connection) -> None:
    """Crea el esquema completo del almacen crudo sin borrar datos existentes."""
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS corridas_ingesta (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inicio_utc TEXT NOT NULL,
            fin_utc TEXT,
            agentes_objetivo TEXT,
            archivos_evaluados INTEGER DEFAULT 0,
            archivos_procesados INTEGER DEFAULT 0,
            registros_insertados INTEGER DEFAULT 0,
            registros_duplicados INTEGER DEFAULT 0,
            errores INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS fuentes_archivo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agente TEXT NOT NULL,
            ruta_origen TEXT NOT NULL UNIQUE,
            extension TEXT,
            tamano_bytes INTEGER DEFAULT 0,
            mtime_utc TEXT,
            sha256_archivo TEXT,
            primera_ingesta_utc TEXT NOT NULL,
            ultima_ingesta_utc TEXT NOT NULL,
            estado TEXT NOT NULL,
            detalle_error TEXT DEFAULT '',
            total_registros INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS esquemas_sqlite (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fuente_id INTEGER NOT NULL REFERENCES fuentes_archivo(id),
            agente TEXT NOT NULL,
            nombre_objeto TEXT NOT NULL,
            tipo_objeto TEXT NOT NULL,
            sql_ddl TEXT,
            filas_estimadas INTEGER DEFAULT 0,
            UNIQUE(fuente_id, tipo_objeto, nombre_objeto)
        );

        CREATE TABLE IF NOT EXISTS eventos_crudos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fuente_id INTEGER NOT NULL REFERENCES fuentes_archivo(id),
            agente TEXT NOT NULL,
            tabla_o_seccion TEXT DEFAULT '',
            indice_registro INTEGER DEFAULT 0,
            conversation_id TEXT DEFAULT '',
            timestamp_evento TEXT DEFAULT '',
            tipo_evento TEXT DEFAULT '',
            modelo TEXT DEFAULT '',
            input_tokens INTEGER,
            output_tokens INTEGER,
            cache_read_tokens INTEGER,
            exit_code INTEGER,
            truncado INTEGER DEFAULT 0,
            tamano_chars INTEGER DEFAULT 0,
            payload_crudo TEXT NOT NULL,
            sha256_registro TEXT NOT NULL UNIQUE
        );

        CREATE INDEX IF NOT EXISTS idx_eventos_agente_tipo
            ON eventos_crudos(agente, tipo_evento);
        CREATE INDEX IF NOT EXISTS idx_eventos_conv
            ON eventos_crudos(conversation_id);
        CREATE INDEX IF NOT EXISTS idx_eventos_fuente
            ON eventos_crudos(fuente_id);
        """
    )


def _extraer_campos_json(obj: Any, ruta: Path) -> dict[str, Any]:
    """Extrae metadatos comunes si el registro es un diccionario JSON conocido."""
    if not isinstance(obj, dict):
        return {}
    conv = str(
        obj.get("conversation_id")
        or obj.get("session_id")
        or obj.get("sessionID")
        or ""
    )
    if not conv and ruta.name == "transcript.jsonl":
        # ~/.gemini/antigravity/brain/<conv_id>/.system_generated/logs/transcript.jsonl
        partes = ruta.parts
        if len(partes) >= 4:
            conv = partes[-4]

    ts = str(obj.get("created_at") or obj.get("timestamp") or obj.get("time_created") or "")
    tipo = str(obj.get("type") or obj.get("role") or "")
    modelo = str(obj.get("model") or obj.get("modelID") or "")

    usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
    in_t = obj.get("input_tokens") if obj.get("input_tokens") is not None else usage.get("input_tokens")
    out_t = obj.get("output_tokens") if obj.get("output_tokens") is not None else usage.get("output_tokens")
    ca_t = obj.get("cache_read_tokens") if obj.get("cache_read_tokens") is not None else usage.get("cache_read_input_tokens")

    exit_code = obj.get("exit_code")
    truncado = 1 if obj.get("truncated_fields") else 0

    def _a_int(v: Any) -> Optional[int]:
        if v is None or isinstance(v, bool):
            return None
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    return {
        "conversation_id": conv[:200],
        "timestamp_evento": ts[:80],
        "tipo_evento": tipo[:100],
        "modelo": modelo[:150],
        "input_tokens": _a_int(in_t),
        "output_tokens": _a_int(out_t),
        "cache_read_tokens": _a_int(ca_t),
        "exit_code": _a_int(exit_code),
        "truncado": truncado,
    }


def _registrar_fuente(
    conn: sqlite3.Connection,
    agente: str,
    ruta: Path,
    tamano_bytes: int,
    mtime_utc: str,
    sha256_file: str,
    estado: str,
    detalle_error: str = "",
) -> int:
    ahora = _ahora_utc()
    row = conn.execute(
        "SELECT id FROM fuentes_archivo WHERE ruta_origen = ?;",
        (str(ruta),),
    ).fetchone()
    if row:
        fuente_id = int(row[0])
        conn.execute(
            """
            UPDATE fuentes_archivo
            SET agente=?, extension=?, tamano_bytes=?, mtime_utc=?, sha256_archivo=?,
                ultima_ingesta_utc=?, estado=?, detalle_error=?
            WHERE id=?;
            """,
            (agente, ruta.suffix.lower(), tamano_bytes, mtime_utc, sha256_file, ahora, estado, detalle_error[:500], fuente_id),
        )
        return fuente_id
    cur = conn.execute(
        """
        INSERT INTO fuentes_archivo (
            agente, ruta_origen, extension, tamano_bytes, mtime_utc, sha256_archivo,
            primera_ingesta_utc, ultima_ingesta_utc, estado, detalle_error
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (agente, str(ruta), ruta.suffix.lower(), tamano_bytes, mtime_utc, sha256_file, ahora, ahora, estado, detalle_error[:500]),
    )
    return int(cur.lastrowid or 0)


def _insertar_evento(
    conn: sqlite3.Connection,
    fuente_id: int,
    agente: str,
    tabla_o_seccion: str,
    indice: int,
    payload: str,
    meta: dict[str, Any],
) -> bool:
    sha_reg = _sha256_texto(f"{fuente_id}:{tabla_o_seccion}:{indice}:{payload}")
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO eventos_crudos (
            fuente_id, agente, tabla_o_seccion, indice_registro,
            conversation_id, timestamp_evento, tipo_evento, modelo,
            input_tokens, output_tokens, cache_read_tokens,
            exit_code, truncado, tamano_chars, payload_crudo, sha256_registro
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            fuente_id,
            agente,
            tabla_o_seccion,
            indice,
            meta.get("conversation_id", ""),
            meta.get("timestamp_evento", ""),
            meta.get("tipo_evento", ""),
            meta.get("modelo", ""),
            meta.get("input_tokens"),
            meta.get("output_tokens"),
            meta.get("cache_read_tokens"),
            meta.get("exit_code"),
            int(meta.get("truncado", 0)),
            len(payload),
            payload,
            sha_reg,
        ),
    )
    return cur.rowcount == 1


def _ingestar_archivo_texto(
    conn: sqlite3.Connection,
    fuente_id: int,
    agente: str,
    ruta: Path,
) -> tuple[int, int]:
    ext = ruta.suffix.lower()
    insertados = 0
    duplicados = 0
    texto = ruta.read_text(encoding="utf-8", errors="replace")

    if ext == ".jsonl":
        for idx, linea in enumerate(texto.splitlines(), start=1):
            limpia = linea.strip()
            if not limpia:
                continue
            try:
                obj = json.loads(limpia)
            except Exception:
                obj = None
            meta = _extraer_campos_json(obj, ruta)
            if _insertar_evento(conn, fuente_id, agente, "jsonl", idx, limpia, meta):
                insertados += 1
            else:
                duplicados += 1
    elif ext == ".json":
        try:
            obj = json.loads(texto)
        except Exception:
            obj = None
        if isinstance(obj, list):
            for idx, item in enumerate(obj, start=1):
                raw_item = json.dumps(item, ensure_ascii=False)
                meta = _extraer_campos_json(item, ruta)
                if _insertar_evento(conn, fuente_id, agente, "json_array", idx, raw_item, meta):
                    insertados += 1
                else:
                    duplicados += 1
        else:
            meta = _extraer_campos_json(obj, ruta)
            if _insertar_evento(conn, fuente_id, agente, "json", 1, texto, meta):
                insertados += 1
            else:
                duplicados += 1
    else:
        for idx, linea in enumerate(texto.splitlines(), start=1):
            if not linea.strip():
                continue
            if _insertar_evento(conn, fuente_id, agente, "log", idx, linea, {}):
                insertados += 1
            else:
                duplicados += 1

    return insertados, duplicados


def _ingestar_sqlite_externo(
    conn: sqlite3.Connection,
    fuente_id: int,
    agente: str,
    ruta: Path,
    max_filas_tabla: int,
    tablas_excluidas: frozenset[str] = frozenset(),
) -> tuple[int, int]:
    insertados = 0
    duplicados = 0
    ext_conn = abrir_sqlite_ro(ruta)
    ext_conn.row_factory = sqlite3.Row
    try:
        objetos = ext_conn.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name;"
        ).fetchall()
        tablas: list[str] = []
        for obj in objetos:
            tipo = str(obj["type"])
            nombre = str(obj["name"])
            ddl = str(obj["sql"] or "")
            filas_est = 0
            if tipo == "table":
                tablas.append(nombre)
                try:
                    c = ext_conn.execute(f'SELECT COUNT(*) FROM "{nombre}";').fetchone()
                    filas_est = int(c[0]) if c else 0
                except Exception:
                    filas_est = -1
            conn.execute(
                """
                INSERT INTO esquemas_sqlite (fuente_id, agente, nombre_objeto, tipo_objeto, sql_ddl, filas_estimadas)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(fuente_id, tipo_objeto, nombre_objeto) DO UPDATE SET
                    sql_ddl=excluded.sql_ddl,
                    filas_estimadas=excluded.filas_estimadas;
                """,
                (fuente_id, agente, nombre, tipo, ddl, filas_est),
            )

        for tabla in tablas:
            if tabla.lower() in tablas_excluidas:
                continue
            try:
                cur = ext_conn.execute(f'SELECT * FROM "{tabla}" LIMIT ?;', (max_filas_tabla,))
            except Exception:
                continue
            for idx, row in enumerate(cur, start=1):
                d = {
                    k: (v.decode("utf-8", errors="replace") if isinstance(v, (bytes, bytearray)) else v)
                    for k, v in dict(row).items()
                }
                payload = json.dumps(d, ensure_ascii=False, default=str)
                meta = _extraer_campos_json(d, ruta)
                if not meta.get("tipo_evento"):
                    meta["tipo_evento"] = tabla
                if _insertar_evento(conn, fuente_id, agente, tabla, idx, payload, meta):
                    insertados += 1
                else:
                    duplicados += 1
    finally:
        ext_conn.close()
    return insertados, duplicados


def ingestar_archivo(
    conn: sqlite3.Connection,
    agente: str,
    ruta: Path,
    max_bytes: int = MAX_BYTES_DEFECTO,
    max_filas_tabla: int = MAX_FILAS_TABLA_DEFECTO,
    excluir_sensibles: bool = False,
) -> dict[str, Any]:
    """Ingesta un archivo individual (`.jsonl`, `.json`, `.log`, `.db`, `.sqlite`, `.sqlite3`)."""
    ruta = Path(ruta)
    if not ruta.is_file():
        return {"ok": False, "error": "no_es_archivo", "insertados": 0, "duplicados": 0}
    try:
        st = ruta.stat()
    except OSError as exc:
        return {"ok": False, "error": type(exc).__name__, "insertados": 0, "duplicados": 0}

    mtime_utc = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
    if st.st_size > max_bytes:
        _registrar_fuente(conn, agente, ruta, st.st_size, mtime_utc, "", "omitido", f"excede_max_bytes:{max_bytes}")
        return {"ok": True, "omitido": True, "insertados": 0, "duplicados": 0}

    try:
        sha_file = _sha256_archivo(ruta)
    except OSError as exc:
        _registrar_fuente(
            conn,
            agente,
            ruta,
            st.st_size,
            mtime_utc,
            "",
            "error",
            f"{type(exc).__name__}: {exc}",
        )
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "insertados": 0, "duplicados": 0}
    prev = conn.execute(
        "SELECT id, sha256_archivo, estado FROM fuentes_archivo WHERE ruta_origen = ?;",
        (str(ruta),),
    ).fetchone()
    if prev and prev[1] == sha_file and prev[2] == "ok":
        return {"ok": True, "sin_cambios": True, "insertados": 0, "duplicados": 0}

    fuente_id = _registrar_fuente(conn, agente, ruta, st.st_size, mtime_utc, sha_file, "ok")
    try:
        ext = ruta.suffix.lower()
        if ext in (".db", ".sqlite", ".sqlite3"):
            excl = TABLAS_SENSIBLES_DEFECTO if excluir_sensibles else frozenset()
            ins, dup = _ingestar_sqlite_externo(
                conn,
                fuente_id,
                agente,
                ruta,
                max_filas_tabla=max_filas_tabla,
                tablas_excluidas=excl,
            )
        else:
            ins, dup = _ingestar_archivo_texto(conn, fuente_id, agente, ruta)
        total = conn.execute(
            "SELECT COUNT(*) FROM eventos_crudos WHERE fuente_id = ?;",
            (fuente_id,),
        ).fetchone()[0]
        conn.execute(
            "UPDATE fuentes_archivo SET total_registros = ?, estado = 'ok', detalle_error = '' WHERE id = ?;",
            (int(total), fuente_id),
        )
        return {"ok": True, "insertados": ins, "duplicados": dup}
    except Exception as exc:
        conn.execute(
            "UPDATE fuentes_archivo SET estado = 'error', detalle_error = ? WHERE id = ?;",
            (f"{type(exc).__name__}: {exc}"[:500], fuente_id),
        )
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "insertados": 0, "duplicados": 0}


def resumen_almacen_crudo(ruta_db: Optional[Path] = None) -> dict[str, Any]:
    """Devuelve contadores agregados del almacen crudo (sin exponer prompts)."""
    db_path = Path(ruta_db) if ruta_db is not None else RUTA_ALMACEN_DEFECTO
    if not db_path.is_file():
        return {"ok": False, "error": f"No existe el almacen crudo: {db_path}"}
    conn = abrir_sqlite_ro(db_path)
    try:
        por_agente = [
            {"agente": r[0], "archivos": r[1], "registros": r[2], "mb": round((r[3] or 0) / (1024 * 1024), 2)}
            for r in conn.execute(
                "SELECT agente, COUNT(*), SUM(total_registros), SUM(tamano_bytes) "
                "FROM fuentes_archivo GROUP BY agente ORDER BY SUM(total_registros) DESC;"
            )
        ]
        total_ev = conn.execute("SELECT COUNT(*) FROM eventos_crudos;").fetchone()[0]
        total_esq = conn.execute("SELECT COUNT(*) FROM esquemas_sqlite;").fetchone()[0]
        return {
            "ok": True,
            "ruta_db": str(db_path),
            "tamano_db_mb": round(db_path.stat().st_size / (1024 * 1024), 2),
            "total_eventos_crudos": int(total_ev),
            "total_objetos_esquema": int(total_esq),
            "por_agente": por_agente,
        }
    finally:
        conn.close()
