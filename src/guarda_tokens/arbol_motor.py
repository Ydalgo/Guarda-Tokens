# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Motor de enrutamiento en arbol hibrido para Guarda Tokens (`gt`).

Combina:
- Tronco estatico por dominio (`fs.*`, `code.*`, `test.*`, `log.*`, `data.*`,
  `git.*`, `audit.*`, `deps.*`) para telemetria exacta por nodo.
- Hojas adaptativas: `fs.read` con cache por ETag/SHA-256 (anti-relectura),
  `fs.tree` compacto y delegacion `git.*` -> `gtm` (GitHub Token Manager).
- Middleware automatico de reparacion JSON (`json_reparador.reparar_json`).
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Optional

from guarda_tokens.actualizador import ejecutar_actualizacion
from guarda_tokens.auditor import generar_informe_compacto
from guarda_tokens.configuracion import (
    DIR_EXCLUIR,
    JOB_TIMEOUT_S_DEFECTO,
    MAX_DETALLE_CHARS,
    SYNC_WAIT_MS_DEFECTO,
    sha256_archivo,
)
from guarda_tokens.dependencias import verificar_dependencias
from guarda_tokens.ecosistema import diagnosticar_ecosistema
from guarda_tokens.estadisticas import (
    bytes_json_salida,
    estimar_baseline_archivo,
    guardar_etag_cache,
    leer_etag_cache,
    registrar_evento_ahorro,
)
from guarda_tokens.herramientas_ahorro import (
    buscar_json,
    consulta_sqlite_compacta,
    mapa_simbolos,
    resumen_log,
    verificar_rapido,
)
from guarda_tokens.jobs import GestorJobs
from guarda_tokens.json_reparador import reparar_json, validar_esquema

HandlerNodo = Callable[[dict[str, Any]], dict[str, Any]]


def _parsear_spec_batch(spec: str) -> dict[str, Any]:
    """Parsea specs compactas `ruta`, `ruta:L1-L2` o `ruta#simbolo` (soporta `C:\\...`)."""
    s = (spec or "").strip()
    if "#" in s:
        ruta, sym = s.rsplit("#", 1)
        return {"path": ruta, "symbol": sym}
    m = re.match(r"^(.*):(\d+)-(\d+)$", s)
    if m:
        return {"path": m.group(1), "start": int(m.group(2)), "end": int(m.group(3))}
    return {"path": s}


def listar_arbol_compacto(
    ruta: str | Path = ".",
    max_depth: int = 3,
    limite: int = 80,
    metricas: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Devuelve un arbol compacto de directorios/archivos omitiendo ruido."""
    base = Path(ruta)
    if not base.is_dir():
        return {"ok": False, "error": f"No existe el directorio: {base}"}

    items: list[str] = []
    bytes_brutos = 0
    truncado = False
    base_len = len(base.resolve().parts)

    for raiz, dirs, archivos in os.walk(base):
        p_raiz = Path(raiz)
        prof = len(p_raiz.resolve().parts) - base_len
        if prof >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = sorted(d for d in dirs if d.lower() not in DIR_EXCLUIR)

        for nombre in sorted(archivos):
            if len(items) >= max(1, int(limite)):
                truncado = True
                break
            completo = p_raiz / nombre
            rel = completo.relative_to(base).as_posix()
            bytes_brutos += len(str(completo.resolve()).encode("utf-8", errors="replace")) + 1
            items.append(rel)
        if truncado:
            break

    if metricas is not None:
        metricas["bytes_baseline"] = bytes_brutos
        metricas["tipo_medicion"] = "real" if bytes_brutos > 0 else "solo_salida"

    return {
        "ok": True,
        "raiz": str(base),
        "total": len(items),
        "truncado": truncado,
        "items": items,
    }


def _delegar_cli(
    nombre_bin: str,
    args: list[str],
    *,
    cwd: Optional[str] = None,
    timeout_s: int = JOB_TIMEOUT_S_DEFECTO,
    sugerencia: Optional[str] = None,
) -> dict[str, Any]:
    """Delega operaciones en un CLI hermano del ecosistema sin duplicar logica."""
    ejecutable = shutil.which(nombre_bin)
    if not ejecutable:
        return {
            "ok": False,
            "error": f"No se encontro '{nombre_bin}' en PATH.",
            "sugerencia": sugerencia or f"Instala/habilita `{nombre_bin}` para delegar esta operacion.",
        }
    try:
        proc = subprocess.run(
            [ejecutable, *args],
            cwd=cwd or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, int(timeout_s)),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "estado": "timeout", "error": f"{nombre_bin} excedio {timeout_s}s"}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}

    salida = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    res: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "salida": salida[:MAX_DETALLE_CHARS],
        "error": err[:MAX_DETALLE_CHARS] if proc.returncode != 0 else "",
    }
    if salida.startswith("{") or salida.startswith("["):
        try:
            res["json_data"] = json.loads(salida)
        except json.JSONDecodeError:
            pass
    return res


def _delegar_gtm(args: list[str], cwd: Optional[str] = None, timeout_s: int = JOB_TIMEOUT_S_DEFECTO) -> dict[str, Any]:
    """Delega operaciones Git/GitHub en `gtm` sin duplicar logica ni tokens."""
    return _delegar_cli(
        "gtm",
        args,
        cwd=cwd,
        timeout_s=timeout_s,
        sugerencia="Instala/habilita `gtm` para ejecutar nodos `git.*`.",
    )


class MotorArbolHibrido:
    """Enrutador en arbol hibrido con cache ETag para `fs.read` y telemetria por nodo."""

    def __init__(self, gestor_jobs: Optional[GestorJobs] = None) -> None:
        self._cache_etag: dict[str, str] = {}
        self._cache_contenido: dict[str, list[str]] = {}
        self.gestor_jobs = gestor_jobs
        self._telemetria: dict[str, dict[str, int]] = defaultdict(
            lambda: {"llamadas": 0, "errores": 0, "bytes_salida": 0, "cache_hits": 0}
        )
        self._nodos: dict[str, HandlerNodo] = {
            "fs.read": self._nodo_fs_read,
            "fs.read_batch": self._nodo_fs_read_batch,
            "fs.tree": self._nodo_fs_tree,
            "code.symbols": self._nodo_code_symbols,
            "code.search": self._nodo_code_search,
            "test.verify": self._nodo_test_verify,
            "log.summary": self._nodo_log_summary,
            "data.sql": self._nodo_data_sql,
            "git.gtm": self._nodo_git_gtm,
            "norma.run": self._nodo_norma_run,
            "eco.doctor": lambda _d: diagnosticar_ecosistema(),
            "eco.update": self._nodo_eco_update,
            "audit.report": self._nodo_audit_report,
            "job.inbox": self._nodo_job_inbox,
            "deps.check": lambda _d: verificar_dependencias(),
        }

    def listar_nodos(self) -> list[str]:
        return sorted(self._nodos)

    def registrar_nodo(self, nombre: str, handler: HandlerNodo) -> None:
        """Permite acoplar hojas/plugins dinamicos al arbol sin tocar el tronco."""
        self._nodos[nombre] = handler

    def telemetria(self) -> dict[str, dict[str, int]]:
        return {k: dict(v) for k, v in sorted(self._telemetria.items())}

    def ejecutar(
        self,
        nodo: str,
        payload: Any = None,
        *,
        origen: str = "motor",
        registrar_stats: bool = True,
    ) -> dict[str, Any]:
        handler = self._nodos.get(nodo)
        if handler is None:
            return {
                "ok": False,
                "error": f"Nodo desconocido: {nodo!r}",
                "nodos_validos": self.listar_nodos(),
            }

        t0 = time.perf_counter()
        rep = reparar_json(payload if payload is not None else {})
        if not rep.get("ok"):
            self._telemetria[nodo]["llamadas"] += 1
            self._telemetria[nodo]["errores"] += 1
            return rep

        data = rep["data"]
        if not isinstance(data, dict):
            self._telemetria[nodo]["llamadas"] += 1
            self._telemetria[nodo]["errores"] += 1
            return {
                "ok": False,
                "error": "El payload del nodo debe ser un objeto JSON.",
                "sugerencia": 'Ejemplo: {"path": "archivo.py"}',
            }

        metricas: dict[str, Any] = {}
        if nodo == "test.verify":
            res = verificar_rapido(
                archivos_py=data.get("py"),
                archivos_js=data.get("js"),
                unittest_dir=data.get("unittest_dir"),
                unittest_pattern=data.get("unittest_pattern"),
                python_bin=data.get("python_bin"),
                pythonpath=data.get("pythonpath"),
                metricas=metricas,
            )
        else:
            res = handler(data)
        if rep.get("reparado"):
            res = dict(res)
            res["json_reparado"] = rep.get("cambios", [])

        ok = bool(res.get("ok", True))
        cache_hit = bool(res.get("sin_cambios"))
        bytes_sal = bytes_json_salida(res)
        t = self._telemetria[nodo]
        t["llamadas"] += 1
        if not ok:
            t["errores"] += 1
        if cache_hit:
            t["cache_hits"] += 1
        t["bytes_salida"] += bytes_sal

        if registrar_stats:
            dur_ms = int((time.perf_counter() - t0) * 1000)
            b_base = bytes_sal
            tipo_med = "solo_salida"
            obj_hash = ""
            if ok and nodo in ("fs.read", "code.symbols", "log.summary"):
                b_base, tipo_med, obj_hash = estimar_baseline_archivo(
                    nodo,
                    data.get("path"),
                    bytes_sal,
                    cache_hit=cache_hit,
                    start=int(data["start"]) if data.get("start") is not None else None,
                    end=int(data["end"]) if data.get("end") is not None else None,
                )
            elif nodo == "test.verify" and "bytes_baseline" in metricas:
                b_base = max(bytes_sal, int(metricas["bytes_baseline"]))
                tipo_med = str(metricas.get("tipo_medicion") or "solo_salida")
            registrar_evento_ahorro(
                nodo,
                origen=origen,
                ok=ok,
                cache_hit=cache_hit,
                duracion_ms=dur_ms,
                bytes_salida=bytes_sal,
                bytes_baseline=b_base,
                tipo_medicion=tipo_med,
                objetivo_hash=obj_hash,
            )
        return res

    # -- Hojas del arbol -----------------------------------------------------

    def _nodo_fs_read(self, data: dict[str, Any]) -> dict[str, Any]:
        val = validar_esquema(
            data,
            requeridos=("path",),
            defaults={"start": 1, "end": 200, "etag": None, "symbol": None, "fresh": False},
        )
        if not val["ok"]:
            return val
        d = val["data"]
        p = Path(str(d["path"]))
        if not p.is_file():
            return {"ok": False, "error": f"No existe el archivo: {p}"}

        sym_req = d.get("symbol")
        start_req = int(d["start"])
        end_req = int(d["end"])
        if sym_req:
            mapa = mapa_simbolos(p)
            if not mapa.get("ok"):
                return mapa
            simbolos = mapa.get("simbolos") or []
            elegido = next((s for s in simbolos if s.get("nombre") == str(sym_req)), None)
            if elegido is None:
                return {
                    "ok": False,
                    "error": f"Simbolo no encontrado: {sym_req!r}",
                    "disponibles": [s.get("nombre") for s in simbolos[:20]],
                }
            start_req = int(elegido.get("inicio", 1))
            end_req = int(elegido.get("fin", start_req + 60))

        etag_actual = sha256_archivo(p)[:16]
        clave = f"{p.resolve()}:{start_req}:{end_req}"
        fresh = bool(d.get("fresh"))
        etag_prev = None if fresh else (d.get("etag") or self._cache_etag.get(clave) or leer_etag_cache(clave))
        if etag_prev and etag_prev == etag_actual:
            resp_hit: dict[str, Any] = {
                "ok": True,
                "sin_cambios": True,
                "etag": etag_actual,
                "path": str(p),
            }
            if sym_req:
                resp_hit["simbolo"] = str(sym_req)
            return resp_hit

        lineas = p.read_text(encoding="utf-8", errors="replace").splitlines()
        inicio = max(1, start_req)
        fin = max(inicio, min(len(lineas), end_req))
        slice_nuevo = lineas[inicio - 1 : fin]
        contenido_nuevo = "\n".join(slice_nuevo)
        prev_slice = None if fresh else self._cache_contenido.get(clave)

        self._cache_etag[clave] = etag_actual
        self._cache_contenido[clave] = slice_nuevo
        guardar_etag_cache(clave, etag_actual)

        # Solo en memoria (privacidad): devuelve diff compacto si ahorra tokens frente al rango completo.
        if prev_slice is not None and prev_slice != slice_nuevo:
            diff_lines = list(
                difflib.unified_diff(prev_slice, slice_nuevo, lineterm="", n=2)
            )
            diff_text = "\n".join(diff_lines[2:]) if len(diff_lines) > 2 else "\n".join(diff_lines)
            if diff_text and len(diff_text) < len(contenido_nuevo):
                resp_diff: dict[str, Any] = {
                    "ok": True,
                    "sin_cambios": False,
                    "es_diff": True,
                    "etag": etag_actual,
                    "path": str(p),
                    "rango": [inicio, fin],
                    "total_lineas": len(lineas),
                    "diff": diff_text,
                }
                if sym_req:
                    resp_diff["simbolo"] = str(sym_req)
                return resp_diff

        resp: dict[str, Any] = {
            "ok": True,
            "sin_cambios": False,
            "etag": etag_actual,
            "path": str(p),
            "rango": [inicio, fin],
            "total_lineas": len(lineas),
            "contenido": contenido_nuevo,
        }
        if sym_req:
            resp["simbolo"] = str(sym_req)
        return resp

    def _nodo_fs_read_batch(self, data: dict[str, Any]) -> dict[str, Any]:
        """Lee multiples archivos/rangos/simbolos en 1 sola llamada."""
        val = validar_esquema(data, requeridos=("items",), defaults={"fresh": False})
        if not val["ok"]:
            return val
        items = val["data"]["items"]
        if not isinstance(items, list) or not items:
            return {"ok": False, "error": "'items' debe ser una lista no vacia de especificaciones."}
        fresh = bool(val["data"].get("fresh"))
        resultados: list[dict[str, Any]] = []
        ok_todos = True
        for it in items:
            if isinstance(it, dict):
                spec = {**it, "fresh": bool(it.get("fresh", fresh))}
            else:
                spec = _parsear_spec_batch(str(it))
                spec["fresh"] = fresh
            r = self._nodo_fs_read(spec)
            if not r.get("ok"):
                ok_todos = False
            resultados.append(r)
        return {"ok": ok_todos, "total": len(resultados), "items": resultados}

    def _nodo_fs_tree(self, data: dict[str, Any]) -> dict[str, Any]:
        return listar_arbol_compacto(
            ruta=data.get("dir") or ".",
            max_depth=int(data.get("depth") or 3),
            limite=int(data.get("limit") or 80),
        )

    def _nodo_code_symbols(self, data: dict[str, Any]) -> dict[str, Any]:
        val = validar_esquema(data, requeridos=("path",), defaults={"etag": None, "fresh": False})
        if not val["ok"]:
            return val
        d = val["data"]
        p = Path(str(d["path"]))
        if not p.is_file():
            return {"ok": False, "error": f"No existe el archivo: {p}"}
        etag_actual = sha256_archivo(p)[:16]
        clave = f"symbols:{p.resolve()}"
        fresh = bool(d.get("fresh"))
        etag_prev = None if fresh else (d.get("etag") or self._cache_etag.get(clave) or leer_etag_cache(clave))
        if etag_prev and etag_prev == etag_actual:
            return {"ok": True, "sin_cambios": True, "etag": etag_actual, "archivo": str(p)}
        res = mapa_simbolos(p)
        if res.get("ok"):
            res = {**res, "sin_cambios": False, "etag": etag_actual}
            self._cache_etag[clave] = etag_actual
            guardar_etag_cache(clave, etag_actual)
        return res

    def _nodo_code_search(self, data: dict[str, Any]) -> dict[str, Any]:
        val = validar_esquema(
            data,
            requeridos=("pattern",),
            defaults={"dir": ".", "limit": 25, "ext": None, "group": False},
        )
        if not val["ok"]:
            return val
        d = val["data"]
        return buscar_json(
            d["dir"],
            d["pattern"],
            limite=int(d["limit"]),
            extensiones=d.get("ext"),
            agrupado=bool(d.get("group")),
        )

    def _nodo_test_verify(self, data: dict[str, Any]) -> dict[str, Any]:
        return verificar_rapido(
            archivos_py=data.get("py"),
            archivos_js=data.get("js"),
            unittest_dir=data.get("unittest_dir"),
            unittest_pattern=data.get("unittest_pattern"),
            python_bin=data.get("python_bin"),
            pythonpath=data.get("pythonpath"),
        )

    def _nodo_log_summary(self, data: dict[str, Any]) -> dict[str, Any]:
        val = validar_esquema(data, requeridos=("path",), defaults={"lines": 25})
        return resumen_log(val["data"]["path"], lineas=int(val["data"]["lines"])) if val["ok"] else val

    def _nodo_data_sql(self, data: dict[str, Any]) -> dict[str, Any]:
        val = validar_esquema(data, requeridos=("db_path", "query"), defaults={"limit": 20})
        if not val["ok"]:
            return val
        d = val["data"]
        return consulta_sqlite_compacta(d["db_path"], d["query"], limite=int(d["limit"]))

    def _nodo_git_gtm(self, data: dict[str, Any]) -> dict[str, Any]:
        args = data.get("args")
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return {
                "ok": False,
                "error": "El nodo git.gtm requiere `args` como lista de strings.",
                "sugerencia": 'Ejemplo: {"args": ["status"]}',
            }
        return _delegar_gtm(args, cwd=data.get("cwd"), timeout_s=int(data.get("timeout_s") or JOB_TIMEOUT_S_DEFECTO))

    def _nodo_norma_run(self, data: dict[str, Any]) -> dict[str, Any]:
        args = data.get("args")
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return {
                "ok": False,
                "error": "El nodo norma.run requiere `args` como lista de strings.",
                "sugerencia": 'Ejemplo: {"args": ["estado"]}',
            }
        return _delegar_cli(
            "norma",
            args,
            cwd=data.get("cwd"),
            timeout_s=int(data.get("timeout_s") or JOB_TIMEOUT_S_DEFECTO),
            sugerencia="Instala/habilita `norma` para ejecutar nodos `norma.*`.",
        )

    def _nodo_eco_update(self, data: dict[str, Any]) -> dict[str, Any]:
        return ejecutar_actualizacion(
            check_only=bool(data.get("check_only", True)),
            pull=bool(data.get("pull", True)),
            update_integrations=bool(data.get("update_integrations", True)),
            sync_ecosystem=bool(data.get("sync_ecosystem", False)),
            tools_dir=data.get("tools_dir"),
        )

    def _nodo_audit_report(self, data: dict[str, Any]) -> dict[str, Any]:
        return generar_informe_compacto(data.get("db_path"), limite=int(data.get("limit") or 12))

    def _nodo_job_inbox(self, data: dict[str, Any]) -> dict[str, Any]:
        gestor = self.gestor_jobs or GestorJobs()
        return gestor.recoger_bandeja(
            conversation_id=data.get("conversation_id"),
            limpiar=bool(data.get("clean", False)),
        )
