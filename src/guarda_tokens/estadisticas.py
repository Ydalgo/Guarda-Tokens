# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Registro estadistico persistente en SQLite del ahorro de tokens de `gt`.

Almacena metricas compactas y respetuosas con la privacidad (sin contenido de
archivos, prompts, secretos ni rutas completas sensibles) cada vez que un
agente invoca `gt` por CLI, API HTTP o `MotorArbolHibrido`.

Heuristica de conversion:
- `1 token ≈ 4 bytes UTF-8` (consistente con `auditor.py`).
- Solo se marca `tipo_medicion="real"` cuando existe un baseline medido de
  forma objetiva (por ejemplo, tamano real del archivo frente a `fs.read`,
  `code.symbols` o `log.summary`, o salida bruta capturada frente a
  `test.verify`). El resto se registra como `solo_salida` para no inflar
  cifras artificialmente.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from guarda_tokens import configuracion
from guarda_tokens.configuracion import ahora_utc_iso, sha256_texto

_ESQUEMA_SQL = """
CREATE TABLE IF NOT EXISTS eventos_ahorro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    origen TEXT NOT NULL,
    operacion TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 1,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    duracion_ms INTEGER NOT NULL DEFAULT 0,
    bytes_salida INTEGER NOT NULL DEFAULT 0,
    bytes_baseline INTEGER NOT NULL DEFAULT 0,
    bytes_ahorrados INTEGER NOT NULL DEFAULT 0,
    tokens_salida INTEGER NOT NULL DEFAULT 0,
    tokens_baseline INTEGER NOT NULL DEFAULT 0,
    tokens_ahorrados INTEGER NOT NULL DEFAULT 0,
    tipo_medicion TEXT NOT NULL DEFAULT 'solo_salida',
    proyecto TEXT NOT NULL DEFAULT '',
    objetivo_hash TEXT NOT NULL DEFAULT '',
    extra_json TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_eventos_ahorro_ts ON eventos_ahorro(timestamp);
CREATE INDEX IF NOT EXISTS idx_eventos_ahorro_op ON eventos_ahorro(operacion);
CREATE INDEX IF NOT EXISTS idx_eventos_ahorro_origen ON eventos_ahorro(origen);

CREATE TABLE IF NOT EXISTS eventos_paralelismo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    job_id TEXT NOT NULL,
    nodo TEXT NOT NULL,
    modo TEXT NOT NULL,
    estado TEXT NOT NULL,
    duracion_ms INTEGER NOT NULL DEFAULT 0,
    espera_agente_ms INTEGER NOT NULL DEFAULT 0,
    tiempo_paralelo_ms INTEGER NOT NULL DEFAULT 0,
    proyecto TEXT NOT NULL DEFAULT '',
    inicio_utc TEXT NOT NULL DEFAULT '',
    retorno_202_utc TEXT NOT NULL DEFAULT '',
    fin_bg_utc TEXT NOT NULL DEFAULT '',
    turno_liberado_utc TEXT NOT NULL DEFAULT '',
    tiempo_paralelo_confirmado_ms INTEGER NOT NULL DEFAULT 0,
    fuente_sello TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_eventos_paralelismo_ts ON eventos_paralelismo(timestamp);

CREATE TABLE IF NOT EXISTS cache_etag_lecturas (
    clave_hash TEXT PRIMARY KEY,
    etag TEXT NOT NULL,
    actualizado_utc TEXT NOT NULL
);
"""

_COLS_PARALELISMO_EXTRA: tuple[tuple[str, str], ...] = (
    ("inicio_utc", "TEXT NOT NULL DEFAULT ''"),
    ("retorno_202_utc", "TEXT NOT NULL DEFAULT ''"),
    ("fin_bg_utc", "TEXT NOT NULL DEFAULT ''"),
    ("turno_liberado_utc", "TEXT NOT NULL DEFAULT ''"),
    ("tiempo_paralelo_confirmado_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("fuente_sello", "TEXT NOT NULL DEFAULT ''"),
)


def resolver_ruta_db_estadisticas(ruta_db: Optional[str | Path] = None) -> Path:
    """Resuelve la ruta efectiva de la BD SQLite de estadisticas."""
    if ruta_db is not None and str(ruta_db).strip():
        return Path(ruta_db)
    env_override = os.environ.get("GT_STATS_DB")
    if env_override and env_override.strip():
        return Path(env_override)
    env_user_dir = os.environ.get("GT_USER_DATA_DIR")
    if env_user_dir and env_user_dir.strip():
        return Path(env_user_dir) / "estadisticas_ahorro.db"
    return configuracion.RUTA_DB_ESTADISTICAS


def estadisticas_habilitadas() -> bool:
    """Indica si el registro automatico de estadisticas esta habilitado."""
    env_val = os.environ.get("GT_STATS_ENABLED")
    if env_val is not None:
        return env_val.strip().lower() not in ("0", "false", "no", "off")
    return configuracion.ESTADISTICAS_ACTIVAS


def tokens_desde_bytes(n_bytes: int) -> int:
    """Estimacion conservadora de tokens a partir de bytes UTF-8 (`~4 bytes/token`)."""
    n = max(0, int(n_bytes))
    if n == 0:
        return 0
    return (n + 3) // 4


def _migrar_columnas_paralelismo(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(eventos_paralelismo);")}
    for nombre, ddl in _COLS_PARALELISMO_EXTRA:
        if nombre not in cols:
            conn.execute(f"ALTER TABLE eventos_paralelismo ADD COLUMN {nombre} {ddl};")


def _parsear_iso_utc(valor: str) -> Optional[datetime]:
    s = (valor or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _conectar_rw(ruta_db: Path) -> sqlite3.Connection:
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(ruta_db), timeout=0.5)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=500;")
    conn.executescript(_ESQUEMA_SQL)
    _migrar_columnas_paralelismo(conn)
    return conn


def _conectar_ro(ruta_db: Path) -> sqlite3.Connection:
    """Abre SQLite en solo lectura con fallback `immutable=1` para sandboxes sin acceso a `-shm`."""
    resuelta = ruta_db.resolve()
    try:
        conn = sqlite3.connect(f"file:{resuelta}?mode=ro", uri=True, timeout=0.5)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1;").fetchone()
        return conn
    except sqlite3.OperationalError:
        return sqlite3.connect(f"file:{resuelta}?mode=ro&immutable=1", uri=True, timeout=0.5)


def inicializar_db_estadisticas(ruta_db: Optional[str | Path] = None) -> Path:
    """Crea la base de datos SQLite y sus indices si aun no existen."""
    destino = resolver_ruta_db_estadisticas(ruta_db)
    conn = _conectar_rw(destino)
    conn.close()
    return destino


def bytes_json_salida(resultado: Any) -> int:
    """Calcula el tamano exacto en bytes UTF-8 de la respuesta JSON compacta."""
    try:
        return len(json.dumps(resultado, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError):
        return len(str(resultado).encode("utf-8", errors="replace"))


def calcular_bytes_rango_archivo(ruta: str | Path, start: int = 1, end: int = 200) -> int:
    """Calcula los bytes UTF-8 de un rango `[start, end]` de un archivo de texto."""
    p = Path(ruta)
    if not p.is_file():
        return 0
    try:
        lineas = p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        inicio = max(1, int(start))
        fin = max(inicio, min(len(lineas), int(end)))
        fragmento = "".join(lineas[inicio - 1 : fin])
        return len(fragmento.encode("utf-8", errors="replace"))
    except OSError:
        return 0


def estimar_baseline_archivo(
    operacion: str,
    ruta: Optional[str | Path],
    bytes_salida: int,
    *,
    cache_hit: bool = False,
    start: Optional[int] = None,
    end: Optional[int] = None,
) -> tuple[int, str, str]:
    """Devuelve `(bytes_baseline, tipo_medicion, objetivo_hash)` para operaciones sobre archivos."""
    if not ruta:
        return bytes_salida, "solo_salida", ""
    p = Path(ruta)
    obj_hash = sha256_texto(str(p.resolve()) if p.exists() else str(p))[:12]
    if not p.is_file():
        return bytes_salida, "solo_salida", obj_hash

    try:
        tam_archivo = int(p.stat().st_size)
    except OSError:
        return bytes_salida, "solo_salida", obj_hash

    if operacion == "fs.read" and cache_hit:
        if start is not None and end is not None:
            tam_rango = calcular_bytes_rango_archivo(p, start=start, end=end)
            baseline = max(bytes_salida, tam_rango if tam_rango > 0 else tam_archivo)
        else:
            baseline = max(bytes_salida, tam_archivo)
        return baseline, "real", obj_hash

    if operacion in ("fs.read", "code.symbols", "log.summary"):
        return max(bytes_salida, tam_archivo), "real", obj_hash

    return bytes_salida, "solo_salida", obj_hash


def registrar_evento_ahorro(
    operacion: str,
    *,
    origen: str = "cli",
    ok: bool = True,
    cache_hit: bool = False,
    duracion_ms: int = 0,
    bytes_salida: int = 0,
    bytes_baseline: Optional[int] = None,
    tipo_medicion: str = "solo_salida",
    objetivo_hash: str = "",
    proyecto: Optional[str] = None,
    extra: Optional[dict[str, Any]] = None,
    ruta_db: Optional[str | Path] = None,
) -> bool:
    """Persiste un evento de uso/ahorro en SQLite sin interrumpir la operacion principal."""
    if not estadisticas_habilitadas() and ruta_db is None:
        return False

    b_sal = max(0, int(bytes_salida))
    if bytes_baseline is None:
        b_base = b_sal
    else:
        b_base = max(b_sal, int(bytes_baseline))
    b_aho = max(0, b_base - b_sal)

    t_sal = tokens_desde_bytes(b_sal)
    t_base = max(t_sal, tokens_desde_bytes(b_base))
    t_aho = max(0, t_base - t_sal)

    tipo = tipo_medicion if tipo_medicion in ("real", "estimado", "solo_salida") else "solo_salida"
    proy = proyecto if proyecto is not None else Path.cwd().name
    proy_seguro = str(proy)[:80]
    obj_h = str(objetivo_hash or "")[:16]
    extra_str = ""
    if extra:
        try:
            extra_str = json.dumps(extra, ensure_ascii=False, separators=(",", ":"))[:300]
        except (TypeError, ValueError):
            extra_str = ""

    destino = resolver_ruta_db_estadisticas(ruta_db)
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _conectar_rw(destino)
        conn.execute(
            """
            INSERT INTO eventos_ahorro (
                timestamp, origen, operacion, ok, cache_hit, duracion_ms,
                bytes_salida, bytes_baseline, bytes_ahorrados,
                tokens_salida, tokens_baseline, tokens_ahorrados,
                tipo_medicion, proyecto, objetivo_hash, extra_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                ahora_utc_iso(),
                str(origen or "cli")[:24],
                str(operacion or "desconocida")[:48],
                1 if ok else 0,
                1 if cache_hit else 0,
                max(0, int(duracion_ms)),
                b_sal,
                b_base,
                b_aho,
                t_sal,
                t_base,
                t_aho,
                tipo,
                proy_seguro,
                obj_h,
                extra_str,
            ),
        )
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def registrar_evento_paralelismo(
    job_id: str,
    nodo: str,
    *,
    modo: str,
    estado: str,
    duracion_ms: int,
    sync_wait_ms: int,
    inicio_utc: str = "",
    retorno_202_utc: str = "",
    fin_bg_utc: str = "",
    proyecto: Optional[str] = None,
    ruta_db: Optional[str | Path] = None,
) -> bool:
    """Registra en SQLite el tiempo desacoplado en segundo plano y sus sellos UTC."""
    if not estadisticas_habilitadas() and ruta_db is None:
        return False

    dur = max(0, int(duracion_ms))
    if modo == "async_202":
        espera = min(dur, max(0, int(sync_wait_ms)))
        paralelo = max(0, dur - espera)
    else:
        modo = "sync"
        espera = dur
        paralelo = 0

    proy = str(proyecto if proyecto is not None else Path.cwd().name)[:80]
    destino = resolver_ruta_db_estadisticas(ruta_db)
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _conectar_rw(destino)
        conn.execute(
            """
            INSERT INTO eventos_paralelismo (
                timestamp, job_id, nodo, modo, estado,
                duracion_ms, espera_agente_ms, tiempo_paralelo_ms, proyecto,
                inicio_utc, retorno_202_utc, fin_bg_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                ahora_utc_iso(),
                str(job_id or "")[:32],
                str(nodo or "desconocido")[:48],
                modo,
                str(estado or "desconocido")[:24],
                dur,
                espera,
                paralelo,
                proy,
                str(inicio_utc or "")[:40],
                str(retorno_202_utc or "")[:40],
                str(fin_bg_utc or "")[:40],
            ),
        )
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def confirmar_sello_paralelismo(
    job_id: str,
    turno_liberado_utc: Optional[str] = None,
    *,
    fuente: str = "hook_host",
    ruta_db: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Confirma tiempo real en paralelo (coste 0 tokens) con un sello del host o `gt audit`.

    Calcula `tiempo_paralelo_confirmado_ms = max(0, fin_bg_utc - max(retorno_202_utc, turno_liberado_utc))`.
    Si el host libero el input despues de terminar el job, el tiempo confirmado es 0.
    """
    if not job_id or not str(job_id).strip():
        return {"ok": False, "error": "job_id requerido"}
    sello_str = (turno_liberado_utc or ahora_utc_iso()).strip()
    dt_sello = _parsear_iso_utc(sello_str)
    if dt_sello is None:
        return {"ok": False, "error": f"Timestamp ISO-8601 invalido: {sello_str!r}"}

    fuente_norm = str(fuente or "hook_host")[:32]
    destino = resolver_ruta_db_estadisticas(ruta_db)
    if not destino.is_file():
        return {"ok": False, "error": f"No existe la BD: {destino}"}

    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _conectar_rw(destino)
        row = conn.execute(
            """
            SELECT id, retorno_202_utc, fin_bg_utc, modo
            FROM eventos_paralelismo
            WHERE job_id = ?
            ORDER BY id DESC
            LIMIT 1;
            """,
            (str(job_id).strip(),),
        ).fetchone()
        if row is None:
            return {"ok": False, "error": f"Job no encontrado en estadisticas: {job_id}"}

        row_id, ret_str, fin_str, modo = row
        confirmado_ms = 0
        if modo == "async_202":
            dt_fin = _parsear_iso_utc(str(fin_str or ""))
            dt_ret = _parsear_iso_utc(str(ret_str or ""))
            if dt_fin is not None:
                dt_inicio_real = max(dt_ret, dt_sello) if dt_ret is not None else dt_sello
                confirmado_ms = max(0, int((dt_fin - dt_inicio_real).total_seconds() * 1000))

        conn.execute(
            """
            UPDATE eventos_paralelismo
            SET turno_liberado_utc = ?, tiempo_paralelo_confirmado_ms = ?, fuente_sello = ?
            WHERE id = ?;
            """,
            (dt_sello.isoformat(), confirmado_ms, fuente_norm, int(row_id)),
        )
        conn.commit()
        return {
            "ok": True,
            "job_id": str(job_id).strip(),
            "turno_liberado_utc": dt_sello.isoformat(),
            "fuente_sello": fuente_norm,
            "tiempo_paralelo_confirmado_ms": confirmado_ms,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def leer_etag_cache(clave: str, ruta_db: Optional[str | Path] = None) -> Optional[str]:
    """Lee el ETag persistente para una clave `ruta:inicio:fin` (sin guardar contenido ni ruta)."""
    if not estadisticas_habilitadas() and ruta_db is None:
        return None
    db_path = resolver_ruta_db_estadisticas(ruta_db)
    if not db_path.is_file():
        return None
    clave_h = sha256_texto(str(clave))[:24]
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _conectar_ro(db_path)
        tiene = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cache_etag_lecturas';"
        ).fetchone()
        if not tiene:
            return None
        row = conn.execute(
            "SELECT etag FROM cache_etag_lecturas WHERE clave_hash = ?;",
            (clave_h,),
        ).fetchone()
        return str(row[0]) if row and row[0] else None
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def guardar_etag_cache(clave: str, etag: str, ruta_db: Optional[str | Path] = None) -> bool:
    """Guarda el ETag persistente para una clave `ruta:inicio:fin` (privado: solo hash)."""
    if not estadisticas_habilitadas() and ruta_db is None:
        return False
    if not etag:
        return False
    destino = resolver_ruta_db_estadisticas(ruta_db)
    clave_h = sha256_texto(str(clave))[:24]
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = _conectar_rw(destino)
        conn.execute(
            """
            INSERT INTO cache_etag_lecturas (clave_hash, etag, actualizado_utc)
            VALUES (?, ?, ?)
            ON CONFLICT(clave_hash) DO UPDATE SET etag = excluded.etag, actualizado_utc = excluded.actualizado_utc;
            """,
            (clave_h, str(etag)[:32], ahora_utc_iso()),
        )
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def cruzar_turnos_con_paralelismo(
    timestamps_usuario: list[str],
    *,
    ruta_db: Optional[str | Path] = None,
) -> int:
    """Confirma offline (coste 0 tokens) jobs `async_202` si hubo mensaje de usuario antes de `fin_bg_utc`."""
    if not timestamps_usuario:
        return 0
    if not estadisticas_habilitadas() and ruta_db is None:
        return 0
    destino = resolver_ruta_db_estadisticas(ruta_db)
    if not destino.is_file():
        return 0

    dts_usuario = sorted(dt for ts in timestamps_usuario if (dt := _parsear_iso_utc(ts)) is not None)
    if not dts_usuario:
        return 0

    conn: Optional[sqlite3.Connection] = None
    confirmados = 0
    try:
        conn = _conectar_rw(destino)
        pendientes = conn.execute(
            """
            SELECT job_id, retorno_202_utc, fin_bg_utc
            FROM eventos_paralelismo
            WHERE modo = 'async_202'
              AND fuente_sello = ''
              AND retorno_202_utc != ''
              AND fin_bg_utc != '';
            """
        ).fetchall()
    except Exception:
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    for job_id, ret_str, fin_str in pendientes:
        dt_ret = _parsear_iso_utc(str(ret_str))
        dt_fin = _parsear_iso_utc(str(fin_str))
        if dt_ret is None or dt_fin is None or dt_fin <= dt_ret:
            continue
        dt_match = next((dt for dt in dts_usuario if dt_ret < dt < dt_fin), None)
        if dt_match is not None:
            res = confirmar_sello_paralelismo(
                str(job_id),
                dt_match.isoformat(),
                fuente="audit_mensaje_usuario",
                ruta_db=destino,
            )
            if res.get("ok") and int(res.get("tiempo_paralelo_confirmado_ms") or 0) > 0:
                confirmados += 1
    return confirmados


def resumen_estadisticas(
    ruta_db: Optional[str | Path] = None,
    *,
    dias: Optional[int] = None,
    operacion: Optional[str] = None,
    limite_recientes: int = 0,
) -> dict[str, Any]:
    """Devuelve un resumen estadistico compacto de tokens ahorrados desde SQLite."""
    db_path = resolver_ruta_db_estadisticas(ruta_db)
    if not db_path.is_file():
        return {
            "ok": True,
            "db_path": str(db_path),
            "db_existe": False,
            "filtros": {"dias": dias, "operacion": operacion},
            "resumen": {
                "llamadas": 0,
                "llamadas_ok": 0,
                "errores": 0,
                "cache_hits": 0,
                "llamadas_medidas": 0,
                "bytes_salida": 0,
                "bytes_baseline": 0,
                "bytes_ahorrados": 0,
                "tokens_salida": 0,
                "tokens_baseline": 0,
                "tokens_ahorrados": 0,
                "pct_ahorro": 0.0,
                "pct_ahorro_medido": 0.0,
                "duracion_media_ms": 0.0,
                "primera_fecha": None,
                "ultima_fecha": None,
            },
            "por_operacion": [],
            "por_origen": [],
            "por_dia": [],
            "paralelismo": {
                "jobs_total": 0,
                "jobs_sync": 0,
                "jobs_async": 0,
                "jobs_confirmados": 0,
                "tiempo_total_bg_ms": 0,
                "tiempo_espera_ms": 0,
                "tiempo_bg_desacoplado_ms": 0,
                "tiempo_paralelo_confirmado_ms": 0,
                "tiempo_paralelo_ms": 0,
            },
            "recientes": [],
        }

    conds: list[str] = []
    params: list[Any] = []
    if dias is not None and int(dias) > 0:
        corte = (datetime.now(timezone.utc) - timedelta(days=int(dias))).isoformat()
        conds.append("timestamp >= ?")
        params.append(corte)
    if operacion:
        conds.append("operacion = ?")
        params.append(str(operacion))
    where = f"WHERE {' AND '.join(conds)}" if conds else ""

    conn = _conectar_ro(db_path)
    try:
        tot = conn.execute(
            f"""
            SELECT
                COUNT(*),
                COALESCE(SUM(CASE WHEN ok = 1 THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(cache_hit), 0),
                COALESCE(SUM(CASE WHEN tipo_medicion = 'real' THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(bytes_salida), 0),
                COALESCE(SUM(bytes_baseline), 0),
                COALESCE(SUM(bytes_ahorrados), 0),
                COALESCE(SUM(tokens_salida), 0),
                COALESCE(SUM(tokens_baseline), 0),
                COALESCE(SUM(tokens_ahorrados), 0),
                COALESCE(AVG(duracion_ms), 0.0),
                MIN(timestamp),
                MAX(timestamp)
            FROM eventos_ahorro
            {where};
            """,
            params,
        ).fetchone()

        med = conn.execute(
            f"""
            SELECT
                COALESCE(SUM(tokens_baseline), 0),
                COALESCE(SUM(tokens_ahorrados), 0)
            FROM eventos_ahorro
            {where + (' AND ' if where else 'WHERE ')} tipo_medicion = 'real';
            """,
            params,
        ).fetchone()

        por_op_rows = conn.execute(
            f"""
            SELECT
                operacion,
                COUNT(*),
                COALESCE(SUM(cache_hit), 0),
                COALESCE(SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(tokens_salida), 0),
                COALESCE(SUM(tokens_baseline), 0),
                COALESCE(SUM(tokens_ahorrados), 0)
            FROM eventos_ahorro
            {where}
            GROUP BY operacion
            ORDER BY SUM(tokens_ahorrados) DESC, COUNT(*) DESC;
            """,
            params,
        ).fetchall()

        por_origen_rows = conn.execute(
            f"""
            SELECT
                origen,
                COUNT(*),
                COALESCE(SUM(tokens_salida), 0),
                COALESCE(SUM(tokens_baseline), 0),
                COALESCE(SUM(tokens_ahorrados), 0)
            FROM eventos_ahorro
            {where}
            GROUP BY origen
            ORDER BY COUNT(*) DESC;
            """,
            params,
        ).fetchall()

        por_dia_rows = conn.execute(
            f"""
            SELECT
                substr(timestamp, 1, 10) AS dia,
                COUNT(*),
                COALESCE(SUM(cache_hit), 0),
                COALESCE(SUM(tokens_salida), 0),
                COALESCE(SUM(tokens_baseline), 0),
                COALESCE(SUM(tokens_ahorrados), 0)
            FROM eventos_ahorro
            {where}
            GROUP BY dia
            ORDER BY dia DESC
            LIMIT 30;
            """,
            params,
        ).fetchall()

        recientes: list[dict[str, Any]] = []
        if int(limite_recientes) > 0:
            rec_rows = conn.execute(
                f"""
                SELECT
                    id, timestamp, origen, operacion, ok, cache_hit, duracion_ms,
                    tokens_salida, tokens_baseline, tokens_ahorrados, tipo_medicion, proyecto
                FROM eventos_ahorro
                {where}
                ORDER BY id DESC
                LIMIT ?;
                """,
                [*params, int(limite_recientes)],
            ).fetchall()
            recientes = [
                {
                    "id": r[0],
                    "timestamp": r[1],
                    "origen": r[2],
                    "operacion": r[3],
                    "ok": bool(r[4]),
                    "cache_hit": bool(r[5]),
                    "duracion_ms": r[6],
                    "tokens_salida": r[7],
                    "tokens_baseline": r[8],
                    "tokens_ahorrados": r[9],
                    "tipo_medicion": r[10],
                    "proyecto": r[11],
                }
                for r in rec_rows
            ]

        paralelismo = {
            "jobs_total": 0,
            "jobs_sync": 0,
            "jobs_async": 0,
            "jobs_confirmados": 0,
            "tiempo_total_bg_ms": 0,
            "tiempo_espera_ms": 0,
            "tiempo_bg_desacoplado_ms": 0,
            "tiempo_paralelo_confirmado_ms": 0,
            "tiempo_paralelo_ms": 0,
        }
        tiene_par = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='eventos_paralelismo';"
        ).fetchone()
        if tiene_par:
            cols_p = {r[1] for r in conn.execute("PRAGMA table_info(eventos_paralelismo);")}
            tiene_conf = "tiempo_paralelo_confirmado_ms" in cols_p and "fuente_sello" in cols_p
            conds_p: list[str] = []
            params_p: list[Any] = []
            if dias is not None and int(dias) > 0:
                corte_p = (datetime.now(timezone.utc) - timedelta(days=int(dias))).isoformat()
                conds_p.append("timestamp >= ?")
                params_p.append(corte_p)
            if operacion:
                conds_p.append("nodo = ?")
                params_p.append(str(operacion))
            where_p = f"WHERE {' AND '.join(conds_p)}" if conds_p else ""
            expr_conf = (
                "COALESCE(SUM(CASE WHEN fuente_sello != '' THEN 1 ELSE 0 END), 0), "
                "COALESCE(SUM(tiempo_paralelo_confirmado_ms), 0)"
                if tiene_conf
                else "0, 0"
            )
            row_p = conn.execute(
                f"""
                SELECT
                    COUNT(*),
                    COALESCE(SUM(CASE WHEN modo = 'sync' THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN modo = 'async_202' THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(duracion_ms), 0),
                    COALESCE(SUM(espera_agente_ms), 0),
                    COALESCE(SUM(tiempo_paralelo_ms), 0),
                    {expr_conf}
                FROM eventos_paralelismo
                {where_p};
                """,
                params_p,
            ).fetchone()
            if row_p:
                bg_ms = int(row_p[5] or 0)
                paralelismo = {
                    "jobs_total": int(row_p[0] or 0),
                    "jobs_sync": int(row_p[1] or 0),
                    "jobs_async": int(row_p[2] or 0),
                    "jobs_confirmados": int(row_p[6] or 0),
                    "tiempo_total_bg_ms": int(row_p[3] or 0),
                    "tiempo_espera_ms": int(row_p[4] or 0),
                    "tiempo_bg_desacoplado_ms": bg_ms,
                    "tiempo_paralelo_confirmado_ms": int(row_p[7] or 0),
                    "tiempo_paralelo_ms": bg_ms,
                }
    finally:
        conn.close()

    t_base = int(tot[9] or 0)
    t_aho = int(tot[10] or 0)
    med_base = int(med[0] or 0)
    med_aho = int(med[1] or 0)

    def _pct(aho: int, base: int) -> float:
        return round((100.0 * aho / base), 1) if base > 0 else 0.0

    return {
        "ok": True,
        "db_path": str(db_path),
        "db_existe": True,
        "filtros": {"dias": dias, "operacion": operacion},
        "resumen": {
            "llamadas": int(tot[0] or 0),
            "llamadas_ok": int(tot[1] or 0),
            "errores": int(tot[2] or 0),
            "cache_hits": int(tot[3] or 0),
            "llamadas_medidas": int(tot[4] or 0),
            "bytes_salida": int(tot[5] or 0),
            "bytes_baseline": int(tot[6] or 0),
            "bytes_ahorrados": int(tot[7] or 0),
            "tokens_salida": int(tot[8] or 0),
            "tokens_baseline": t_base,
            "tokens_ahorrados": t_aho,
            "pct_ahorro": _pct(t_aho, t_base),
            "pct_ahorro_medido": _pct(med_aho, med_base),
            "duracion_media_ms": round(float(tot[11] or 0.0), 1),
            "primera_fecha": tot[12],
            "ultima_fecha": tot[13],
        },
        "por_operacion": [
            {
                "operacion": r[0],
                "llamadas": int(r[1] or 0),
                "cache_hits": int(r[2] or 0),
                "errores": int(r[3] or 0),
                "tokens_salida": int(r[4] or 0),
                "tokens_baseline": int(r[5] or 0),
                "tokens_ahorrados": int(r[6] or 0),
                "pct_ahorro": _pct(int(r[6] or 0), int(r[5] or 0)),
            }
            for r in por_op_rows
        ],
        "por_origen": [
            {
                "origen": r[0],
                "llamadas": int(r[1] or 0),
                "tokens_salida": int(r[2] or 0),
                "tokens_baseline": int(r[3] or 0),
                "tokens_ahorrados": int(r[4] or 0),
                "pct_ahorro": _pct(int(r[4] or 0), int(r[3] or 0)),
            }
            for r in por_origen_rows
        ],
        "por_dia": [
            {
                "dia": r[0],
                "llamadas": int(r[1] or 0),
                "cache_hits": int(r[2] or 0),
                "tokens_salida": int(r[3] or 0),
                "tokens_baseline": int(r[4] or 0),
                "tokens_ahorrados": int(r[5] or 0),
                "pct_ahorro": _pct(int(r[5] or 0), int(r[4] or 0)),
            }
            for r in por_dia_rows
        ],
        "paralelismo": paralelismo,
        "recientes": recientes,
    }


def reiniciar_estadisticas(ruta_db: Optional[str | Path] = None) -> dict[str, Any]:
    """Elimina los eventos registrados en la BD SQLite de estadisticas."""
    db_path = resolver_ruta_db_estadisticas(ruta_db)
    if not db_path.is_file():
        return {"ok": True, "db_path": str(db_path), "eliminados": 0}
    conn = _conectar_rw(db_path)
    try:
        cur = conn.execute("DELETE FROM eventos_ahorro;")
        cur_p = conn.execute("DELETE FROM eventos_paralelismo;")
        conn.commit()
        return {
            "ok": True,
            "db_path": str(db_path),
            "eliminados": int(cur.rowcount or 0),
            "eliminados_paralelismo": int(cur_p.rowcount or 0),
        }
    finally:
        conn.close()
