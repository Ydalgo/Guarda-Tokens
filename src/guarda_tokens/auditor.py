# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Auditor SQLite de transcripts de agentes (`gt audit` / `gt report`).

Extrae tokens reales (`input_tokens`, `output_tokens`, `cache_read_tokens`),
modelo por turno, clasificacion fina de comandos, `salida_chars`, `exit_code`,
truncados y turnos extra por backgrounding / polling (`manage_task`).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Optional

RUTA_DB_DEFECTO = Path("datos") / "historico_prompts.db"
RUTA_BRAIN_DEFECTO = Path.home() / ".gemini" / "antigravity" / "brain"


def _extraer_prompt_usuario(texto: str) -> str:
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", texto, flags=re.DOTALL)
    return m.group(1).strip() if m else texto.strip()


def _limpiar_arg(val: Any) -> str:
    s = str(val or "").strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            un = json.loads(s)
            if isinstance(un, str):
                s = un.strip()
        except Exception:
            s = s[1:-1].strip()
    return s


def _extraer_objetivo_corto(texto: str) -> str:
    m = re.search(r"([a-zA-Z0-9_\-]+\.(?:py|js|ts|css|html|md|json|db|log))", texto)
    return m.group(1) if m else texto[:50]


def clasificar_comando(cmd: str) -> tuple[str, str]:
    """Devuelve `(categoria_fina, objetivo)` para agrupar por intencion real."""
    c = _limpiar_arg(cmd)
    low = c.lower()
    if not c:
        return "cmd:vacio", ""
    if "unittest" in low:
        m = re.search(r"-p\s+([a-zA-Z0-9_.*]+)", c)
        return "python:unittest", (m.group(1) if m else "discover")
    if "pytest" in low:
        return "python:pytest", _extraer_objetivo_corto(c)
    if "py_compile" in low:
        return "python:py_compile", _extraer_objetivo_corto(c)
    if "node --check" in low:
        return "node:check", _extraer_objetivo_corto(c)
    if re.search(r"\bpython(\.exe)?\s+-c\b", low):
        if "sqlite3" in low:
            return "python_c:sqlite3", "consulta_bd"
        if "json" in low:
            return "python_c:json", "procesamiento_json"
        if "ast" in low:
            return "python_c:ast", "analisis_ast"
        return "python_c:otro", c[:60]
    if "select-string" in low or low.startswith("rg ") or low.startswith("grep "):
        obj = _extraer_objetivo_corto(c)
        return f"search:{obj}", obj
    if "get-childitem" in low or low.startswith("dir ") or low.startswith("ls "):
        return "fs:listar", _extraer_objetivo_corto(c)
    if "get-content" in low or low.startswith("cat "):
        if ".log" in low:
            return "logs:leer", _extraer_objetivo_corto(c)
        return "fs:leer_archivo", _extraer_objetivo_corto(c)
    if low.startswith("git ") or " git " in low:
        m = re.search(r"\bgit\s+(status|diff|add|commit|push|pull|log|checkout|branch|reset|restore|show)\b", low)
        sub = m.group(1) if m else "otro"
        return f"git:{sub}", sub
    return "cmd:otro", c.split()[0][:40]


def _clasificar_ruta_archivo(ruta: str) -> str:
    r = _limpiar_arg(ruta).replace("\\", "/")
    if not r:
        return "sin_ruta"
    partes = r.split("/")
    return f"{partes[-2]}/{partes[-1]}" if len(partes) >= 2 else partes[-1]


def _inicializar_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        DROP TABLE IF EXISTS resumen_patrones;
        DROP TABLE IF EXISTS acciones_herramientas;
        DROP TABLE IF EXISTS turnos_prompt;
        DROP TABLE IF EXISTS conversaciones;

        CREATE TABLE conversaciones (
            conversation_id TEXT PRIMARY KEY,
            primera_fecha TEXT,
            ultima_fecha TEXT,
            total_turnos_usuario INTEGER DEFAULT 0,
            total_wakeups_sistema INTEGER DEFAULT 0,
            total_pasos_planner INTEGER DEFAULT 0,
            total_acciones INTEGER DEFAULT 0,
            total_manage_task INTEGER DEFAULT 0,
            total_errores_cmd INTEGER DEFAULT 0,
            total_truncados INTEGER DEFAULT 0,
            input_tokens_real INTEGER DEFAULT 0,
            output_tokens_real INTEGER DEFAULT 0,
            cache_read_tokens_real INTEGER DEFAULT 0,
            salida_chars_total INTEGER DEFAULT 0,
            modelos_detectados TEXT DEFAULT ''
        );

        CREATE TABLE turnos_prompt (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            timestamp TEXT,
            tipo_origen TEXT NOT NULL,
            modelo TEXT,
            prompt_texto TEXT,
            prompt_chars INTEGER DEFAULT 0,
            num_pasos_planner INTEGER DEFAULT 0,
            num_acciones INTEGER DEFAULT 0,
            input_tokens_real INTEGER DEFAULT 0,
            output_tokens_real INTEGER DEFAULT 0,
            cache_read_tokens_real INTEGER DEFAULT 0,
            salida_chars_total INTEGER DEFAULT 0
        );

        CREATE TABLE acciones_herramientas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            turno_id INTEGER,
            timestamp TEXT,
            modelo TEXT,
            herramienta TEXT NOT NULL,
            categoria_fina TEXT NOT NULL,
            objetivo TEXT,
            resumen TEXT,
            comando_o_ruta TEXT,
            args_chars INTEGER DEFAULT 0,
            salida_chars INTEGER DEFAULT 0,
            exit_code INTEGER,
            truncado INTEGER DEFAULT 0
        );

        CREATE TABLE resumen_patrones (
            categoria_fina TEXT PRIMARY KEY,
            herramienta TEXT NOT NULL,
            veces INTEGER DEFAULT 0,
            salida_chars_total INTEGER DEFAULT 0,
            errores INTEGER DEFAULT 0,
            truncados INTEGER DEFAULT 0
        );
        """
    )


def indexar_transcripts(
    dir_brain: Optional[Path] = None,
    ruta_db: Optional[Path] = None,
    filtro_proyecto: Optional[str] = None,
) -> dict[str, Any]:
    """Indexa archivos `transcript.jsonl` en SQLite con tokens reales y clasificacion fina."""
    brain = Path(dir_brain) if dir_brain is not None else RUTA_BRAIN_DEFECTO
    db_path = Path(ruta_db) if ruta_db is not None else RUTA_DB_DEFECTO
    filtro_low = (filtro_proyecto or "").strip().lower()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    _inicializar_db(conn)

    total_conv = total_turnos_usr = total_wakeups = total_acciones = 0
    total_in = total_out = total_cache = 0
    patrones: Counter[tuple[str, str]] = Counter()
    patrones_chars: Counter[tuple[str, str]] = Counter()
    patrones_err: Counter[tuple[str, str]] = Counter()
    patrones_trunc: Counter[tuple[str, str]] = Counter()

    if brain.is_dir():
        for conv_dir in sorted(brain.iterdir()):
            log_path = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            try:
                if not log_path.is_file():
                    continue
                contenido_crudo = log_path.read_text(encoding="utf-8", errors="replace")
            except (PermissionError, OSError):
                continue
            if filtro_low and filtro_low not in contenido_crudo.lower():
                continue

            conv_id = conv_dir.name
            total_conv += 1
            modelos: set[str] = set()
            modelo_actual = "desconocido"
            primera_fecha = ultima_fecha = None
            turno_id_actual: Optional[int] = None
            conv_t_usr = conv_wake = conv_pasos = conv_acc = conv_mng = conv_err = conv_tr = 0
            conv_in = conv_out = conv_cache = conv_sal = 0
            ultimas_acc: list[tuple[int, str, str]] = []

            for linea in contenido_crudo.splitlines():
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    ev = json.loads(linea)
                except Exception:
                    continue
                if not isinstance(ev, dict):
                    continue
                ts = str(ev.get("created_at") or ev.get("timestamp") or "")
                if ts:
                    primera_fecha = primera_fecha or ts
                    ultima_fecha = ts
                ev_type = str(ev.get("type") or "").upper()

                if ev_type == "USER_INPUT":
                    raw_msg = str(ev.get("content") or "")
                    es_wake = "<SYSTEM_MESSAGE>" in raw_msg or "finished with result:" in raw_msg
                    tipo = "wakeup_sistema" if es_wake else "usuario"
                    prompt = _extraer_prompt_usuario(raw_msg)
                    cur = conn.execute(
                        "INSERT INTO turnos_prompt (conversation_id, timestamp, tipo_origen, modelo, prompt_texto, prompt_chars) "
                        "VALUES (?, ?, ?, ?, ?, ?);",
                        (conv_id, ts, tipo, modelo_actual, prompt[:4000], len(prompt)),
                    )
                    turno_id_actual = int(cur.lastrowid or 0)
                    if es_wake:
                        conv_wake += 1
                        total_wakeups += 1
                    else:
                        conv_t_usr += 1
                        total_turnos_usr += 1
                    ultimas_acc = []
                    continue

                if ev_type == "PLANNER_RESPONSE":
                    mod = str(ev.get("model") or "").strip()
                    if mod:
                        modelo_actual = mod
                        modelos.add(mod)
                    in_t = int(ev.get("input_tokens") or 0)
                    out_t = int(ev.get("output_tokens") or 0)
                    ca_t = int(ev.get("cache_read_tokens") or 0)
                    conv_pasos += 1
                    conv_in += in_t
                    conv_out += out_t
                    conv_cache += ca_t
                    total_in += in_t
                    total_out += out_t
                    total_cache += ca_t
                    if turno_id_actual:
                        conn.execute(
                            "UPDATE turnos_prompt SET modelo=?, num_pasos_planner=num_pasos_planner+1, "
                            "input_tokens_real=input_tokens_real+?, output_tokens_real=output_tokens_real+?, "
                            "cache_read_tokens_real=cache_read_tokens_real+? WHERE id=?;",
                            (modelo_actual, in_t, out_t, ca_t, turno_id_actual),
                        )
                    ultimas_acc = []
                    for tc in ev.get("tool_calls") or []:
                        if not isinstance(tc, dict):
                            continue
                        t_name = str(tc.get("name") or "desconocida")
                        args = tc.get("arguments") or tc.get("args") or {}
                        if isinstance(args, str):
                            args_txt = args
                            try:
                                args = json.loads(args)
                            except Exception:
                                args = {}
                        else:
                            args_txt = json.dumps(args, ensure_ascii=False)
                        if not isinstance(args, dict):
                            args = {}
                        resumen = _limpiar_arg(args.get("toolSummary"))
                        if t_name == "run_command":
                            cmd_ruta = _limpiar_arg(args.get("CommandLine"))
                            cat_fina, obj = clasificar_comando(cmd_ruta)
                        elif t_name in ("read_file", "edit_file", "write_file"):
                            cmd_ruta = _limpiar_arg(args.get("Path"))
                            cat_fina = t_name
                            obj = _clasificar_ruta_archivo(cmd_ruta)
                        elif t_name == "manage_task":
                            act = _limpiar_arg(args.get("Action")).lower() or "otro"
                            cmd_ruta = act
                            cat_fina = f"manage_task:{act}"
                            obj = act
                            conv_mng += 1
                        else:
                            cmd_ruta = _limpiar_arg(args.get("query") or args.get("focus") or "")
                            cat_fina = t_name
                            obj = cmd_ruta[:50]
                        cur_a = conn.execute(
                            "INSERT INTO acciones_herramientas (conversation_id, turno_id, timestamp, modelo, herramienta, "
                            "categoria_fina, objetivo, resumen, comando_o_ruta, args_chars) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                            (conv_id, turno_id_actual, ts, modelo_actual, t_name, cat_fina, obj, resumen[:300], cmd_ruta[:1000], len(args_txt)),
                        )
                        ultimas_acc.append((int(cur_a.lastrowid or 0), t_name, cat_fina))
                        conv_acc += 1
                        total_acciones += 1
                        patrones[(t_name, cat_fina)] += 1
                        if turno_id_actual:
                            conn.execute("UPDATE turnos_prompt SET num_acciones=num_acciones+1 WHERE id=?;", (turno_id_actual,))
                    continue

                if ev_type == "GENERIC":
                    out_txt = str(ev.get("content") or "")
                    sal_chars = len(out_txt)
                    exit_code = ev.get("exit_code")
                    truncado = 1 if ev.get("truncated_fields") else 0
                    conv_sal += sal_chars
                    if exit_code not in (None, 0):
                        conv_err += 1
                    if truncado:
                        conv_tr += 1
                    if turno_id_actual:
                        conn.execute(
                            "UPDATE turnos_prompt SET salida_chars_total=salida_chars_total+? WHERE id=?;",
                            (sal_chars, turno_id_actual),
                        )
                    if ultimas_acc:
                        acc_id, t_name, cat_fina = ultimas_acc.pop(0)
                        conn.execute(
                            "UPDATE acciones_herramientas SET salida_chars=?, exit_code=?, truncado=? WHERE id=?;",
                            (sal_chars, exit_code, truncado, acc_id),
                        )
                        patrones_chars[(t_name, cat_fina)] += sal_chars
                        if exit_code not in (None, 0):
                            patrones_err[(t_name, cat_fina)] += 1
                        if truncado:
                            patrones_trunc[(t_name, cat_fina)] += 1

            conn.execute(
                "INSERT INTO conversaciones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                (
                    conv_id, primera_fecha, ultima_fecha, conv_t_usr, conv_wake, conv_pasos,
                    conv_acc, conv_mng, conv_err, conv_tr, conv_in, conv_out, conv_cache,
                    conv_sal, ", ".join(sorted(modelos)),
                ),
            )

    for (t_name, cat_fina), veces in patrones.most_common():
        conn.execute(
            "INSERT OR REPLACE INTO resumen_patrones VALUES (?, ?, ?, ?, ?, ?);",
            (
                cat_fina, t_name, int(veces),
                int(patrones_chars.get((t_name, cat_fina), 0)),
                int(patrones_err.get((t_name, cat_fina), 0)),
                int(patrones_trunc.get((t_name, cat_fina), 0)),
            ),
        )
    conn.commit()
    conn.close()
    return {
        "ruta_db": str(db_path),
        "conversaciones": total_conv,
        "turnos_usuario": total_turnos_usr,
        "wakeups_sistema": total_wakeups,
        "acciones_herramientas": total_acciones,
        "input_tokens_real": total_in,
        "output_tokens_real": total_out,
        "cache_read_tokens_real": total_cache,
    }


def generar_informe_compacto(ruta_db: Optional[Path] = None, limite: int = 12) -> dict[str, Any]:
    """Lee la BD SQLite y devuelve un informe JSON compacto de fugas de tokens."""
    db_path = Path(ruta_db) if ruta_db is not None else RUTA_DB_DEFECTO
    if not db_path.is_file():
        return {"ok": False, "error": f"No existe la base de datos: {db_path}"}
    conn = sqlite3.connect(str(db_path))
    tot = conn.execute(
        "SELECT COUNT(*), SUM(total_turnos_usuario), SUM(total_acciones), SUM(total_manage_task), "
        "SUM(input_tokens_real), SUM(output_tokens_real), SUM(cache_read_tokens_real) FROM conversaciones;"
    ).fetchone()
    top_pat = [
        {"categoria": r[0], "herramienta": r[1], "veces": r[2], "salida_chars": r[3], "errores": r[4], "truncados": r[5]}
        for r in conn.execute(
            "SELECT categoria_fina, herramienta, veces, salida_chars_total, errores, truncados "
            "FROM resumen_patrones ORDER BY salida_chars_total DESC LIMIT ?;",
            (int(limite),),
        )
    ]
    top_read = [
        {"archivo": r[0], "veces": r[1], "salida_chars": r[2]}
        for r in conn.execute(
            "SELECT objetivo, COUNT(*), SUM(salida_chars) FROM acciones_herramientas "
            "WHERE herramienta='read_file' GROUP BY objetivo ORDER BY SUM(salida_chars) DESC LIMIT ?;",
            (int(limite),),
        )
    ]
    conn.close()
    return {
        "ok": True,
        "conversaciones": tot[0] or 0,
        "turnos_usuario": tot[1] or 0,
        "acciones": tot[2] or 0,
        "manage_task": tot[3] or 0,
        "input_tokens_real": tot[4] or 0,
        "output_tokens_real": tot[5] or 0,
        "cache_read_tokens_real": tot[6] or 0,
        "top_patrones": top_pat,
        "top_read_file": top_read,
    }
