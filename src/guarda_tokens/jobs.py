# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Protocolo de comunicacion no bloqueante `job.*` para Guarda Tokens (`gt`).

Evita bucles de polling (`manage_task:status`) y esperas infinitas:
1. Toda tarea se ejecuta con `sync_wait_ms` y `timeout_s` duro (`max_reintentos: 0`).
2. Si termina dentro de `sync_wait_ms`, devuelve `http_status: 200` con resumen compacto.
3. Si excede `sync_wait_ms`, persiste el estado en `datos/jobs/<job_id>.json` y
   devuelve `http_status: 202` con `accion_agente: "FINALIZAR_TURNO"` y
   `polling_permitido: False`.
4. Al terminar o vencer `timeout_s`, deja el sobre listo en `datos/jobs/bandeja/`
   para entregar un unico aviso consolidado encabezado por `[JOB <job_id>]` y la
   correlacion al prompt de origen.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from guarda_tokens.configuracion import (
    JOB_TIMEOUT_S_DEFECTO,
    MAX_DETALLE_CHARS,
    RUTA_DIR_JOBS,
    SYNC_WAIT_MS_DEFECTO,
    ahora_utc_iso,
)
from guarda_tokens.estadisticas import registrar_evento_paralelismo


def _nuevo_job_id() -> str:
    return f"j-{secrets.token_hex(4)}"


def _recortar(texto: Any, limite: int = MAX_DETALLE_CHARS) -> str:
    s = str(texto or "").strip()
    return s if len(s) <= limite else (s[:limite] + "...")


def formatear_prompt_retorno(job: dict[str, Any]) -> str:
    """Construye el encabezado compacto de retorno correlacionado al `job_id`."""
    jid = job.get("job_id", "desconocido")
    etiq = job.get("etiqueta_prompt") or job.get("nodo") or "sin_etiqueta"
    est = job.get("estado", "desconocido")
    dur = job.get("duracion_ms", 0)
    res = _recortar(job.get("resumen") or "", 240)
    det = _recortar(job.get("detalles") or "", MAX_DETALLE_CHARS)
    base = f"[JOB {jid} | correlacion: {etiq}] estado={est} duracion_ms={dur} resumen={res}"
    return f"{base}\ndetalles: {det}" if det else base


class GestorJobs:
    """Gestor persistente de tareas con correlacion por `job_id` y bandeja."""

    def __init__(self, dir_jobs: Optional[Path] = None) -> None:
        self.dir_jobs = Path(dir_jobs) if dir_jobs is not None else RUTA_DIR_JOBS
        self.dir_bandeja = self.dir_jobs / "bandeja"
        self.dir_jobs.mkdir(parents=True, exist_ok=True)
        self.dir_bandeja.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _ruta_job(self, job_id: str) -> Path:
        return self.dir_jobs / f"{job_id}.json"

    def _ruta_bandeja(self, job_id: str) -> Path:
        return self.dir_bandeja / f"{job_id}.json"

    def _guardar(self, path: Path, payload: dict[str, Any]) -> None:
        with self._lock:
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def obtener_job(self, job_id: str) -> Optional[dict[str, Any]]:
        p = self._ruta_job(job_id)
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def ejecutar_o_encolar(
        self,
        fn: Callable[[], dict[str, Any]],
        *,
        nodo: str,
        conversation_id: str = "",
        etiqueta_prompt: str = "",
        sync_wait_ms: int = SYNC_WAIT_MS_DEFECTO,
        timeout_s: int = JOB_TIMEOUT_S_DEFECTO,
        on_finish: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> dict[str, Any]:
        """Ejecuta `fn()` esperando hasta `sync_wait_ms`; si tarda mas devuelve `202`."""
        job_id = _nuevo_job_id()
        inicio_mono = time.monotonic()
        ahora = ahora_utc_iso()
        estado_job: dict[str, Any] = {
            "job_id": job_id,
            "nodo": nodo,
            "conversation_id": conversation_id,
            "etiqueta_prompt": etiqueta_prompt or nodo,
            "estado": "en_curso",
            "timeout_s": max(1, int(timeout_s)),
            "max_reintentos": 0,
            "creado_utc": ahora,
            "actualizado_utc": ahora,
            "duracion_ms": 0,
            "resumen": "",
            "detalles": "",
        }
        self._guardar(self._ruta_job(job_id), estado_job)

        listo = threading.Event()
        resultado_holder: dict[str, Any] = {}
        finalizado_flag = {"done": False}

        def _cerrar(estado: str, resumen: str, detalles: str) -> dict[str, Any]:
            with self._lock:
                if finalizado_flag["done"]:
                    return dict(estado_job)
                finalizado_flag["done"] = True
                dur_ms = int((time.monotonic() - inicio_mono) * 1000)
                estado_job.update(
                    {
                        "estado": estado,
                        "actualizado_utc": ahora_utc_iso(),
                        "duracion_ms": dur_ms,
                        "resumen": _recortar(resumen, 240),
                        "detalles": _recortar(detalles, MAX_DETALLE_CHARS),
                    }
                )
                self._ruta_job(job_id).write_text(
                    json.dumps(estado_job, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                sobre = {
                    **estado_job,
                    "prompt_retorno": formatear_prompt_retorno(estado_job),
                }
                resultado_holder["sobre"] = sobre
                return sobre

        def _worker() -> None:
            try:
                raw = fn()
                ok = bool(raw.get("ok", True)) if isinstance(raw, dict) else True
                resumen = (
                    raw.get("resumen")
                    or ("OK" if ok else raw.get("error") or "Error")
                    if isinstance(raw, dict)
                    else str(raw)
                )
                detalles = ""
                if isinstance(raw, dict) and not ok:
                    detalles = json.dumps(raw, ensure_ascii=False)
                _cerrar("ok" if ok else "error", str(resumen), detalles)
            except Exception as exc:
                _cerrar("error", type(exc).__name__, str(exc))
            finally:
                listo.set()

        t_work = threading.Thread(target=_worker, daemon=True)
        t_work.start()

        espera_s = max(0.0, float(sync_wait_ms) / 1000.0)
        if listo.wait(timeout=espera_s):
            sobre = resultado_holder["sobre"]
            registrar_evento_paralelismo(
                job_id,
                nodo,
                modo="sync",
                estado=str(sobre["estado"]),
                duracion_ms=int(sobre["duracion_ms"]),
                sync_wait_ms=int(sync_wait_ms),
                inicio_utc=ahora,
                fin_bg_utc=str(sobre["actualizado_utc"]),
            )
            return {
                "http_status": 200,
                "ok": sobre["estado"] == "ok",
                "job_id": job_id,
                "estado": sobre["estado"],
                "duracion_ms": sobre["duracion_ms"],
                "resumen": sobre["resumen"],
                "detalles": sobre["detalles"] or None,
            }

        # Supero sync_wait_ms: cerrar turno del agente y vigilar en segundo plano.
        retorno_202_utc = ahora_utc_iso()

        def _watcher() -> None:
            restante = max(0.05, float(estado_job["timeout_s"]) - (time.monotonic() - inicio_mono))
            if not listo.wait(timeout=restante):
                sobre = _cerrar(
                    "timeout",
                    f"Timeout duro de {estado_job['timeout_s']}s alcanzado",
                    "Proceso excedio timeout_s (max_reintentos=0).",
                )
            else:
                sobre = resultado_holder["sobre"]
            registrar_evento_paralelismo(
                job_id,
                nodo,
                modo="async_202",
                estado=str(sobre["estado"]),
                duracion_ms=int(sobre["duracion_ms"]),
                sync_wait_ms=int(sync_wait_ms),
                inicio_utc=ahora,
                retorno_202_utc=retorno_202_utc,
                fin_bg_utc=str(sobre["actualizado_utc"]),
            )
            self._guardar(self._ruta_bandeja(job_id), sobre)
            if on_finish is not None:
                try:
                    on_finish(sobre)
                except Exception:
                    pass

        threading.Thread(target=_watcher, daemon=True).start()

        return {
            "http_status": 202,
            "ok": True,
            "estado": "asincrono_no_bloqueante",
            "job_id": job_id,
            "conversation_id": conversation_id,
            "etiqueta_prompt": estado_job["etiqueta_prompt"],
            "accion_agente": "FINALIZAR_TURNO",
            "polling_permitido": False,
            "timeout_s": estado_job["timeout_s"],
            "max_reintentos": 0,
            "canal_retorno": "nuevo_prompt",
            "nota": f"Cierra tu turno ahora. Recibiras un aviso [JOB {job_id}] al terminar o vencer timeout_s.",
        }

    def recoger_bandeja(
        self,
        conversation_id: Optional[str] = None,
        limpiar: bool = False,
    ) -> dict[str, Any]:
        """Agrupa (coalescing) notificaciones terminadas en un unico sobre compacto."""
        items: list[dict[str, Any]] = []
        archivos = sorted(self.dir_bandeja.glob("j-*.json"))
        for fp in archivos:
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if conversation_id and data.get("conversation_id") != conversation_id:
                continue
            items.append(data)
            if limpiar:
                try:
                    fp.unlink()
                except OSError:
                    pass

        prompts = [it.get("prompt_retorno") or formatear_prompt_retorno(it) for it in items]
        return {
            "ok": True,
            "total": len(items),
            "jobs": [
                {
                    "job_id": it.get("job_id"),
                    "etiqueta_prompt": it.get("etiqueta_prompt"),
                    "estado": it.get("estado"),
                    "duracion_ms": it.get("duracion_ms"),
                    "resumen": it.get("resumen"),
                }
                for it in items
            ],
            "prompt_consolidado": "\n---\n".join(prompts),
        }
