# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Auditor SQLite de transcripts de agentes (`gt audit` / `gt report`).

Extrae tokens reales (`input_tokens`, `output_tokens`, `cache_read_tokens`),
modelo por turno, clasificacion fina de comandos, `salida_chars`, `exit_code`,
truncados y turnos extra por backgrounding / polling (`manage_task`).

Incluye modo `--privacy-strict` (`privacy_strict=True`) para omitir por
completo `prompt_texto`, `comando_o_ruta` y `resumen`, sustituyendo
identificadores y rutas por hashes cortos locales con sal.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from guarda_tokens.adaptadores import obtener_adaptador
from guarda_tokens.configuracion import (
    RUTA_BRAIN_ANTIGRAVITY as RUTA_BRAIN_DEFECTO,
    RUTA_DB_AUDITOR as RUTA_DB_DEFECTO,
    abrir_sqlite_ro,
    sha256_texto,
)
from guarda_tokens.estadisticas import cruzar_turnos_con_paralelismo

_ETIQUETAS_OBJETIVO_SEGURAS = {
    "discover",
    "consulta_bd",
    "procesamiento_json",
    "analisis_ast",
    "status",
    "diff",
    "add",
    "commit",
    "push",
    "pull",
    "log",
    "checkout",
    "branch",
    "reset",
    "restore",
    "show",
    "otro",
}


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


def _resolver_sal_local(db_path: Path, sal_privacidad: Optional[str]) -> str:
    """Obtiene una sal local estable para hashes en modo estricto."""
    if sal_privacidad:
        return str(sal_privacidad)
    salt_path = db_path.parent / f".{db_path.stem}.salt"
    try:
        if salt_path.is_file():
            val = salt_path.read_text(encoding="utf-8").strip()
            if val:
                return val
        val = secrets.token_hex(16)
        salt_path.write_text(val, encoding="utf-8")
        return val
    except OSError:
        return secrets.token_hex(16)


def _hash_corto(valor: str, prefijo: str, sal: str) -> str:
    digest = sha256_texto(f"{sal}:{valor}")[:12]
    return f"{prefijo}#{digest}"


def _extension_segura(ruta: str) -> str:
    suf = Path(ruta.replace("\\", "/")).suffix.lower()
    if re.fullmatch(r"\.[a-z0-9]{1,8}", suf):
        return suf
    return ""


def _sanitizar_categoria_privada(cat_fina: str) -> str:
    """Elimina nombres de archivo embebidos en categorias como `search:archivo.py`."""
    if cat_fina.startswith("search:"):
        resto = cat_fina.split(":", 1)[1]
        ext = _extension_segura(resto)
        return f"search:{ext}" if ext else "search:texto"
    return cat_fina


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


def _objetivo_privado_comando(cat_fina: str, obj: str, sal: str) -> str:
    if obj in _ETIQUETAS_OBJETIVO_SEGURAS:
        return obj
    if not obj:
        return ""
    ext = _extension_segura(obj)
    if ext:
        return f"{_hash_corto(obj, 'obj', sal)}{ext}"
    if cat_fina.startswith("git:"):
        return obj[:20]
    return ""


def _inicializar_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        DROP TABLE IF EXISTS metadatos_auditoria;
        DROP TABLE IF EXISTS resumen_patrones;
        DROP TABLE IF EXISTS acciones_herramientas;
        DROP TABLE IF EXISTS turnos_prompt;
        DROP TABLE IF EXISTS conversaciones;

        CREATE TABLE metadatos_auditoria (
            clave TEXT PRIMARY KEY,
            valor TEXT NOT NULL
        );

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
            modelos_detectados TEXT DEFAULT '',
            origen TEXT DEFAULT 'antigravity'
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
    privacy_strict: bool = False,
    origen: str = "antigravity",
    sal_privacidad: Optional[str] = None,
) -> dict[str, Any]:
    """Indexa transcripts locales en SQLite con tokens reales y clasificacion fina.

    Cuando `privacy_strict=True`:
    - No almacena `prompt_texto`, `comando_o_ruta` ni `resumen`.
    - Sustituye `conversation_id` y nombres de archivo por hashes cortos con sal local.
    - Sanitiza categorias que podrian incluir nombres de archivo (p. ej. `search:.py`).
    """
    adaptador = obtener_adaptador(origen)
    ruta_base = Path(dir_brain) if dir_brain is not None else None
    db_path = Path(ruta_db) if ruta_db is not None else RUTA_DB_DEFECTO

    db_path.parent.mkdir(parents=True, exist_ok=True)
    sal = _resolver_sal_local(db_path, sal_privacidad) if privacy_strict else ""

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    _inicializar_db(conn)
    conn.execute(
        "INSERT INTO metadatos_auditoria (clave, valor) VALUES (?, ?);",
        ("privacy_strict", "1" if privacy_strict else "0"),
    )
    conn.execute(
        "INSERT INTO metadatos_auditoria (clave, valor) VALUES (?, ?);",
        ("origen_principal", adaptador.nombre),
    )

    total_conv = total_turnos_usr = total_wakeups = total_acciones = 0
    total_in = total_out = total_cache = 0
    patrones: Counter[tuple[str, str]] = Counter()
    patrones_chars: Counter[tuple[str, str]] = Counter()
    patrones_err: Counter[tuple[str, str]] = Counter()
    patrones_trunc: Counter[tuple[str, str]] = Counter()

    for sesion in adaptador.iterar_sesiones(ruta_base=ruta_base, filtro_proyecto=filtro_proyecto):
        conv_id = (
            _hash_corto(sesion.conversation_id, "conv", sal)
            if privacy_strict
            else sesion.conversation_id
        )
        total_conv += 1
        modelos: set[str] = set()
        modelo_actual = "desconocido"
        primera_fecha = ultima_fecha = None
        turno_id_actual: Optional[int] = None
        conv_t_usr = conv_wake = conv_pasos = conv_acc = conv_mng = conv_err = conv_tr = 0
        conv_in = conv_out = conv_cache = conv_sal = 0
        ultimas_acc: list[tuple[int, str, str]] = []

        for ev in sesion.eventos:
            if ev.timestamp:
                primera_fecha = primera_fecha or ev.timestamp
                ultima_fecha = ev.timestamp

            if ev.tipo == "turno":
                prompt_guardado = "" if privacy_strict else ev.prompt_texto[:4000]
                cur = conn.execute(
                    "INSERT INTO turnos_prompt (conversation_id, timestamp, tipo_origen, modelo, prompt_texto, prompt_chars) "
                    "VALUES (?, ?, ?, ?, ?, ?);",
                    (conv_id, ev.timestamp, ev.tipo_origen_turno, modelo_actual, prompt_guardado, ev.prompt_chars),
                )
                turno_id_actual = int(cur.lastrowid or 0)
                if ev.tipo_origen_turno == "wakeup_sistema":
                    conv_wake += 1
                    total_wakeups += 1
                else:
                    conv_t_usr += 1
                    total_turnos_usr += 1
                ultimas_acc = []
                continue

            if ev.tipo == "respuesta":
                if ev.modelo:
                    modelo_actual = ev.modelo
                    modelos.add(ev.modelo)
                conv_pasos += 1
                conv_in += ev.input_tokens
                conv_out += ev.output_tokens
                conv_cache += ev.cache_read_tokens
                total_in += ev.input_tokens
                total_out += ev.output_tokens
                total_cache += ev.cache_read_tokens
                if turno_id_actual:
                    conn.execute(
                        "UPDATE turnos_prompt SET modelo=?, num_pasos_planner=num_pasos_planner+1, "
                        "input_tokens_real=input_tokens_real+?, output_tokens_real=output_tokens_real+?, "
                        "cache_read_tokens_real=cache_read_tokens_real+? WHERE id=?;",
                        (modelo_actual, ev.input_tokens, ev.output_tokens, ev.cache_read_tokens, turno_id_actual),
                    )
                ultimas_acc = []
                for tc in ev.tool_calls:
                    t_name = tc.nombre
                    args = tc.argumentos
                    resumen = "" if privacy_strict else _limpiar_arg(args.get("toolSummary"))[:300]
                    if t_name == "run_command":
                        cmd_raw = _limpiar_arg(args.get("CommandLine"))
                        cat_fina, obj = clasificar_comando(cmd_raw)
                        if privacy_strict:
                            cat_fina = _sanitizar_categoria_privada(cat_fina)
                            obj = _objetivo_privado_comando(cat_fina, obj, sal)
                            cmd_ruta = ""
                        else:
                            cmd_ruta = cmd_raw[:1000]
                    elif t_name in ("read_file", "edit_file", "write_file"):
                        ruta_raw = _limpiar_arg(args.get("Path"))
                        cat_fina = t_name
                        if privacy_strict:
                            ext = _extension_segura(ruta_raw)
                            obj = f"{_hash_corto(ruta_raw or 'sin_ruta', 'arch', sal)}{ext}"
                            cmd_ruta = ""
                        else:
                            obj = _clasificar_ruta_archivo(ruta_raw)
                            cmd_ruta = ruta_raw[:1000]
                    elif t_name == "manage_task":
                        act = _limpiar_arg(args.get("Action")).lower() or "otro"
                        cat_fina = f"manage_task:{act}"
                        obj = act
                        cmd_ruta = "" if privacy_strict else act
                        conv_mng += 1
                    else:
                        cmd_raw = _limpiar_arg(args.get("query") or args.get("focus") or "")
                        cat_fina = t_name
                        obj = "" if privacy_strict else cmd_raw[:50]
                        cmd_ruta = "" if privacy_strict else cmd_raw[:1000]

                    cur_a = conn.execute(
                        "INSERT INTO acciones_herramientas (conversation_id, turno_id, timestamp, modelo, herramienta, "
                        "categoria_fina, objetivo, resumen, comando_o_ruta, args_chars) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                        (conv_id, turno_id_actual, ev.timestamp, modelo_actual, t_name, cat_fina, obj, resumen, cmd_ruta, tc.args_chars),
                    )
                    ultimas_acc.append((int(cur_a.lastrowid or 0), t_name, cat_fina))
                    conv_acc += 1
                    total_acciones += 1
                    patrones[(t_name, cat_fina)] += 1
                    if turno_id_actual:
                        conn.execute("UPDATE turnos_prompt SET num_acciones=num_acciones+1 WHERE id=?;", (turno_id_actual,))
                continue

            if ev.tipo == "resultado":
                conv_sal += ev.salida_chars
                if ev.exit_code not in (None, 0):
                    conv_err += 1
                if ev.truncado:
                    conv_tr += 1
                if turno_id_actual:
                    conn.execute(
                        "UPDATE turnos_prompt SET salida_chars_total=salida_chars_total+? WHERE id=?;",
                        (ev.salida_chars, turno_id_actual),
                    )
                if ultimas_acc:
                    acc_id, t_name, cat_fina = ultimas_acc.pop(0)
                    conn.execute(
                        "UPDATE acciones_herramientas SET salida_chars=?, exit_code=?, truncado=? WHERE id=?;",
                        (ev.salida_chars, ev.exit_code, ev.truncado, acc_id),
                    )
                    patrones_chars[(t_name, cat_fina)] += ev.salida_chars
                    if ev.exit_code not in (None, 0):
                        patrones_err[(t_name, cat_fina)] += 1
                    if ev.truncado:
                        patrones_trunc[(t_name, cat_fina)] += 1

        conn.execute(
            "INSERT INTO conversaciones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
            (
                conv_id, primera_fecha, ultima_fecha, conv_t_usr, conv_wake, conv_pasos,
                conv_acc, conv_mng, conv_err, conv_tr, conv_in, conv_out, conv_cache,
                conv_sal, ", ".join(sorted(modelos)), sesion.origen,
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
    ts_usuario = [
        str(r[0])
        for r in conn.execute(
            "SELECT timestamp FROM turnos_prompt WHERE tipo_origen='usuario' AND timestamp IS NOT NULL AND timestamp != '';"
        ).fetchall()
    ]
    conn.close()
    paralelismo_confirmados = cruzar_turnos_con_paralelismo(ts_usuario)
    return {
        "ok": True,
        "ruta_db": str(db_path),
        "origen": adaptador.nombre,
        "privacy_strict": bool(privacy_strict),
        "conversaciones": total_conv,
        "turnos_usuario": total_turnos_usr,
        "wakeups_sistema": total_wakeups,
        "acciones_herramientas": total_acciones,
        "input_tokens_real": total_in,
        "output_tokens_real": total_out,
        "cache_read_tokens_real": total_cache,
        "paralelismo_confirmados": paralelismo_confirmados,
    }


def _estimar_ahorro(conn: sqlite3.Connection) -> dict[str, Any]:
    """Estima ahorro conservador mapeando categorias reales a nodos de `arbol_motor`."""
    total_reads = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(salida_chars), 0) FROM acciones_herramientas WHERE herramienta='read_file';"
    ).fetchone()
    unicos_reads = conn.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT conversation_id, objetivo FROM acciones_herramientas WHERE herramienta='read_file');"
    ).fetchone()[0]
    n_reads = int(total_reads[0] or 0)
    sal_reads = int(total_reads[1] or 0)
    relecturas = max(0, n_reads - int(unicos_reads or 0))
    avg_read = sal_reads // n_reads if n_reads > 0 else 0
    chars_ev_reads = relecturas * max(0, avg_read - 80)

    polling = int(
        conn.execute(
            "SELECT COUNT(*) FROM acciones_herramientas WHERE categoria_fina='manage_task:status';"
        ).fetchone()[0]
        or 0
    )

    nodos: dict[str, dict[str, int]] = {}
    mapa_prefijos = (
        ("test.verify", ("python:unittest", "python:pytest"), 400),
        ("code.search", ("search:",), 600),
        ("log.summary", ("logs:leer",), 400),
        ("fs.tree", ("fs:listar",), 500),
        ("git.gtm", ("git:",), 300),
    )
    chars_ev_otros = 0
    for nodo, prefijos, target_avg in mapa_prefijos:
        veces = 0
        sal_tot = 0
        for cat, cnt, sal in conn.execute(
            "SELECT categoria_fina, veces, salida_chars_total FROM resumen_patrones;"
        ):
            if any(str(cat).startswith(p) for p in prefijos):
                veces += int(cnt or 0)
                sal_tot += int(sal or 0)
        if veces > 0:
            ev = max(0, sal_tot - veces * target_avg)
            chars_ev_otros += ev
            nodos[nodo] = {"llamadas": veces, "chars_actual": sal_tot, "chars_evitables_est": ev}

    if relecturas > 0:
        nodos["fs.read"] = {
            "llamadas": n_reads,
            "relecturas_evitables": relecturas,
            "chars_evitables_est": chars_ev_reads,
        }
    if polling > 0:
        nodos["job.inbox"] = {"polling_evitable": polling}

    chars_ev_total = chars_ev_reads + chars_ev_otros
    return {
        "relecturas_evitables": relecturas,
        "pct_relecturas": round((100.0 * relecturas / n_reads), 1) if n_reads > 0 else 0.0,
        "polling_evitable": polling,
        "chars_evitables_est": chars_ev_total,
        "tokens_evitables_est": chars_ev_total // 4,
        "por_nodo": nodos,
    }


def generar_informe_compacto(ruta_db: Optional[Path] = None, limite: int = 12) -> dict[str, Any]:
    """Lee la BD SQLite y devuelve un informe JSON compacto de fugas de tokens."""
    db_path = Path(ruta_db) if ruta_db is not None else RUTA_DB_DEFECTO
    if not db_path.is_file():
        return {"ok": False, "error": f"No existe la base de datos: {db_path}"}
    conn = abrir_sqlite_ro(db_path)
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';")}
    privacy_strict = False
    if "metadatos_auditoria" in tablas:
        row_priv = conn.execute(
            "SELECT valor FROM metadatos_auditoria WHERE clave='privacy_strict';"
        ).fetchone()
        privacy_strict = bool(row_priv and row_priv[0] == "1")
    cols_conv = {r[1] for r in conn.execute("PRAGMA table_info(conversaciones);")}
    origenes = (
        [r[0] for r in conn.execute("SELECT DISTINCT origen FROM conversaciones ORDER BY origen;")]
        if "origen" in cols_conv
        else ["antigravity"]
    )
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
    ahorro = _estimar_ahorro(conn)
    conn.close()
    return {
        "ok": True,
        "privacy_strict": privacy_strict,
        "origenes": origenes,
        "conversaciones": tot[0] or 0,
        "turnos_usuario": tot[1] or 0,
        "acciones": tot[2] or 0,
        "manage_task": tot[3] or 0,
        "input_tokens_real": tot[4] or 0,
        "output_tokens_real": tot[5] or 0,
        "cache_read_tokens_real": tot[6] or 0,
        "top_patrones": top_pat,
        "top_read_file": top_read,
        "ahorro_estimado": ahorro,
    }
