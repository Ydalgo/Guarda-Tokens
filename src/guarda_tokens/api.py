# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""API HTTP JSON local ligera de Guarda Tokens (`gt serve`) para Antigravity, OpenCode, etc."""

from __future__ import annotations

import errno
import json
import os
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from guarda_tokens import __version__
from guarda_tokens.actualizador import ejecutar_actualizacion
from guarda_tokens.arbol_motor import MotorArbolHibrido
from guarda_tokens.auditor import generar_informe_compacto, indexar_transcripts
from guarda_tokens.configuracion import (
    API_HOST_DEFECTO,
    API_PORT_DEFECTO,
    API_PORT_FALLBACK_INTENTOS,
    JOB_TIMEOUT_S_DEFECTO,
    RUTA_RUNTIME_API,
    SYNC_WAIT_MS_DEFECTO,
)
from guarda_tokens.ecosistema import diagnosticar_ecosistema
from guarda_tokens.estadisticas import (
    bytes_json_salida,
    confirmar_sello_paralelismo,
    estimar_baseline_archivo,
    registrar_evento_ahorro,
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


class HandlerGuardaTokens(BaseHTTPRequestHandler):
    gestor_jobs = GestorJobs()
    motor = MotorArbolHibrido(gestor_jobs=gestor_jobs)

    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def _enviar_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _leer_texto(self) -> str:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return ""
        return self.rfile.read(length).decode("utf-8", errors="replace")

    def _leer_body(self) -> dict[str, Any]:
        raw = self._leer_texto()
        if not raw.strip():
            return {}
        rep = reparar_json(raw)
        if not rep.get("ok"):
            raise ValueError(rep.get("error") or "JSON invalido")
        if not isinstance(rep["data"], dict):
            raise ValueError("Se esperaba un objeto JSON")
        return rep["data"]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        ruta = parsed.path

        if ruta == "/api/health":
            self._enviar_json(HTTPStatus.OK, {"ok": True, "servicio": "guarda-tokens", "version": __version__})
            return
        if ruta == "/api/doctor":
            self._enviar_json(HTTPStatus.OK, diagnosticar_ecosistema())
            return
        if ruta == "/api/symbols":
            t0 = time.perf_counter()
            path = (qs.get("path") or [""])[0]
            res = mapa_simbolos(path)
            b_sal = bytes_json_salida(res)
            b_base, tipo_med, obj_hash = estimar_baseline_archivo("code.symbols", path, b_sal)
            registrar_evento_ahorro(
                "code.symbols",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=b_sal,
                bytes_baseline=b_base,
                tipo_medicion=tipo_med,
                objetivo_hash=obj_hash,
            )
            self._enviar_json(HTTPStatus.OK, res)
            return
        if ruta == "/api/search":
            t0 = time.perf_counter()
            d = (qs.get("dir") or ["."])[0]
            pat = (qs.get("pattern") or [""])[0]
            lim = int((qs.get("limit") or ["25"])[0] or 25)
            res = buscar_json(d, pat, limite=lim)
            registrar_evento_ahorro(
                "code.search",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=bytes_json_salida(res),
            )
            self._enviar_json(HTTPStatus.OK, res)
            return
        if ruta == "/api/log":
            t0 = time.perf_counter()
            path = (qs.get("path") or [""])[0]
            lineas = int((qs.get("lines") or ["25"])[0] or 25)
            res = resumen_log(path, lineas=lineas)
            b_sal = bytes_json_salida(res)
            b_base, tipo_med, obj_hash = estimar_baseline_archivo("log.summary", path, b_sal)
            registrar_evento_ahorro(
                "log.summary",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=b_sal,
                bytes_baseline=b_base,
                tipo_medicion=tipo_med,
                objetivo_hash=obj_hash,
            )
            self._enviar_json(HTTPStatus.OK, res)
            return
        if ruta == "/api/report":
            db_path = (qs.get("db_path") or [None])[0]
            lim = int((qs.get("limit") or ["12"])[0] or 12)
            self._enviar_json(HTTPStatus.OK, generar_informe_compacto(db_path, limite=lim))
            return
        if ruta == "/api/stats":
            db_path = (qs.get("db_path") or [None])[0]
            dias_raw = (qs.get("days") or [None])[0]
            dias = int(dias_raw) if dias_raw else None
            op = (qs.get("op") or [None])[0]
            rec = int((qs.get("recent") or ["0"])[0] or 0)
            self._enviar_json(
                HTTPStatus.OK,
                resumen_estadisticas(db_path, dias=dias, operacion=op, limite_recientes=rec),
            )
            return
        if ruta == "/api/nodes":
            self._enviar_json(HTTPStatus.OK, {"ok": True, "nodos": self.motor.listar_nodos()})
            return
        if ruta == "/api/telemetry":
            self._enviar_json(HTTPStatus.OK, {"ok": True, "telemetria": self.motor.telemetria()})
            return
        if ruta == "/api/jobs/inbox":
            conv_id = (qs.get("conversation_id") or [None])[0]
            clean = (qs.get("clean") or ["0"])[0] in ("1", "true", "True")
            self._enviar_json(HTTPStatus.OK, self.gestor_jobs.recoger_bandeja(conversation_id=conv_id, limpiar=clean))
            return

        self._enviar_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Ruta no encontrada: {ruta}"})

    def do_POST(self) -> None:
        ruta = urlparse(self.path).path
        if ruta == "/api/format-json":
            t0 = time.perf_counter()
            res = reparar_json(self._leer_texto())
            registrar_evento_ahorro(
                "format-json",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=bytes_json_salida(res),
            )
            self._enviar_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
            return

        try:
            body = self._leer_body()
        except Exception as exc:
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        if ruta == "/api/node":
            nodo = str(body.get("node") or "")
            payload = body.get("payload") if "payload" in body else {}
            res = self.motor.ejecutar(nodo, payload, origen="api")
            self._enviar_json(HTTPStatus.OK if res.get("ok", True) else HTTPStatus.BAD_REQUEST, res)
            return
        if ruta == "/api/job":
            nodo = str(body.get("node") or "")
            payload = body.get("payload") if "payload" in body else {}
            res = self.gestor_jobs.ejecutar_o_encolar(
                lambda: self.motor.ejecutar(nodo, payload, origen="job"),
                nodo=nodo,
                conversation_id=str(body.get("conversation_id") or ""),
                etiqueta_prompt=str(body.get("etiqueta_prompt") or ""),
                sync_wait_ms=int(body.get("sync_wait_ms") or SYNC_WAIT_MS_DEFECTO),
                timeout_s=int(body.get("timeout_s") or JOB_TIMEOUT_S_DEFECTO),
            )
            status = HTTPStatus.ACCEPTED if res.get("http_status") == 202 else HTTPStatus.OK
            self._enviar_json(status, res)
            return
        if ruta == "/api/job/turn-released":
            # Hook nativo de host (0 tokens LLM): confirma el instante exacto en que se libero el input.
            res = confirmar_sello_paralelismo(
                job_id=str(body.get("job_id") or ""),
                turno_liberado_utc=body.get("turno_liberado_utc"),
                fuente=str(body.get("fuente") or "hook_host"),
                ruta_db=body.get("db_path"),
            )
            self._enviar_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
            return

        if ruta == "/api/update":
            res = ejecutar_actualizacion(
                check_only=bool(body.get("check_only", True)),
                pull=bool(body.get("pull", True)),
                update_integrations=bool(body.get("update_integrations", True)),
                sync_ecosystem=bool(body.get("sync_ecosystem", False)),
                tools_dir=body.get("tools_dir"),
            )
            self._enviar_json(HTTPStatus.OK if res.get("ok", True) else HTTPStatus.BAD_REQUEST, res)
            return
        if ruta == "/api/verify":
            t0 = time.perf_counter()
            metricas: dict[str, Any] = {}
            res = verificar_rapido(
                archivos_py=body.get("py"),
                archivos_js=body.get("js"),
                unittest_dir=body.get("unittest_dir"),
                unittest_pattern=body.get("unittest_pattern"),
                python_bin=body.get("python_bin"),
                pythonpath=body.get("pythonpath"),
                metricas=metricas,
            )
            registrar_evento_ahorro(
                "test.verify",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=bytes_json_salida(res),
                bytes_baseline=metricas.get("bytes_baseline"),
                tipo_medicion=str(metricas.get("tipo_medicion") or "solo_salida"),
            )
            self._enviar_json(HTTPStatus.OK, res)
            return
        if ruta == "/api/audit":
            try:
                res = indexar_transcripts(
                    dir_brain=body.get("brain_dir"),
                    ruta_db=body.get("db_path"),
                    filtro_proyecto=body.get("project_filter"),
                    privacy_strict=bool(body.get("privacy_strict", False)),
                    origen=str(body.get("source") or "antigravity"),
                    sal_privacidad=body.get("salt"),
                )
            except (NotImplementedError, ValueError) as exc:
                self._enviar_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            self._enviar_json(HTTPStatus.OK, res)
            return
        if ruta == "/api/sql":
            t0 = time.perf_counter()
            res = consulta_sqlite_compacta(
                ruta_db=str(body.get("db_path") or ""),
                query=str(body.get("query") or ""),
                limite=int(body.get("limit") or 20),
            )
            registrar_evento_ahorro(
                "data.sql",
                origen="api",
                ok=bool(res.get("ok", True)),
                duracion_ms=int((time.perf_counter() - t0) * 1000),
                bytes_salida=bytes_json_salida(res),
            )
            self._enviar_json(HTTPStatus.OK, res)
            return

        self._enviar_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Ruta no encontrada: {ruta}"})


def _es_error_puerto_ocupado(exc: OSError) -> bool:
    winerr = getattr(exc, "winerror", None)
    return exc.errno in (errno.EADDRINUSE, errno.EACCES) or winerr in (10048, 10013)


def _escribir_runtime(
    host: str,
    port: int,
    *,
    pid: Optional[int] = None,
    ruta_runtime: Optional[Path | str] = None,
) -> Optional[Path]:
    """Registra la URL/puerto activo de `gt serve` para descubrimiento de conectores."""
    ruta = Path(ruta_runtime) if ruta_runtime else RUTA_RUNTIME_API
    datos = {
        "ok": True,
        "servicio": "guarda-tokens",
        "version": __version__,
        "host": host,
        "port": int(port),
        "url": f"http://{host}:{int(port)}",
        "pid": os.getpid() if pid is None else int(pid),
    }
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(ruta.suffix + ".tmp")
        tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ruta)
        return ruta
    except OSError:
        return None


def _limpiar_runtime(
    ruta_runtime: Optional[Path | str] = None,
    *,
    pid: Optional[int] = None,
) -> bool:
    """Elimina `runtime.json` solo si pertenece al PID indicado."""
    ruta = Path(ruta_runtime) if ruta_runtime else RUTA_RUNTIME_API
    pid_objetivo = os.getpid() if pid is None else int(pid)
    try:
        if not ruta.is_file():
            return False
        actual = json.loads(ruta.read_text(encoding="utf-8"))
        if isinstance(actual, dict) and int(actual.get("pid") or -1) != pid_objetivo:
            return False
        ruta.unlink()
        return True
    except (OSError, ValueError, TypeError):
        return False


def leer_runtime_api(ruta_runtime: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    """Lee el archivo de descubrimiento de la API activa si existe y es valido."""
    ruta = Path(ruta_runtime) if ruta_runtime else RUTA_RUNTIME_API
    try:
        if not ruta.is_file():
            return None
        data = json.loads(ruta.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("url") and data.get("port"):
            return data
    except (OSError, ValueError):
        return None
    return None


def obtener_url_api_activa(
    host_defecto: str = API_HOST_DEFECTO,
    port_defecto: int = API_PORT_DEFECTO,
    *,
    ruta_runtime: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Resuelve la URL activa de la API para conectores (`GT_API_URL` -> `runtime.json` -> defecto)."""
    url_env = (os.environ.get("GT_API_URL") or "").strip().rstrip("/")
    if url_env:
        return {"ok": True, "url": url_env, "fuente": "env"}
    runtime = leer_runtime_api(ruta_runtime=ruta_runtime)
    if runtime:
        return {
            "ok": True,
            "url": str(runtime["url"]),
            "host": runtime.get("host"),
            "port": runtime.get("port"),
            "pid": runtime.get("pid"),
            "fuente": "runtime",
        }
    return {
        "ok": True,
        "url": f"http://{host_defecto}:{int(port_defecto)}",
        "host": host_defecto,
        "port": int(port_defecto),
        "fuente": "defecto",
    }


class _ServidorGuardaTokens(ThreadingHTTPServer):
    """Evita double-bind silencioso en Windows (`SO_REUSEADDR`) al detectar puertos ocupados."""

    allow_reuse_address = os.name != "nt"


def crear_servidor_api(
    host: str = API_HOST_DEFECTO,
    port: int = API_PORT_DEFECTO,
    *,
    fallback_puerto: bool = True,
    max_intentos: int = API_PORT_FALLBACK_INTENTOS,
) -> ThreadingHTTPServer:
    """Crea `ThreadingHTTPServer`, adaptandose a otro puerto libre si esta ocupado."""
    puerto_base = int(port)
    if puerto_base == 0 or not fallback_puerto:
        return _ServidorGuardaTokens((host, puerto_base), HandlerGuardaTokens)

    ultimo_error: Optional[OSError] = None
    for offset in range(max(1, int(max_intentos))):
        candidato = puerto_base + offset
        if candidato > 65535:
            break
        try:
            return _ServidorGuardaTokens((host, candidato), HandlerGuardaTokens)
        except OSError as exc:
            if not _es_error_puerto_ocupado(exc):
                raise
            ultimo_error = exc

    try:
        return _ServidorGuardaTokens((host, 0), HandlerGuardaTokens)
    except OSError:
        if ultimo_error is not None:
            raise ultimo_error
        raise


def iniciar_servidor_api(
    host: str = API_HOST_DEFECTO,
    port: int = API_PORT_DEFECTO,
    *,
    fallback_puerto: bool = True,
    ruta_runtime: Optional[Path | str] = None,
) -> None:
    puerto_solicitado = int(port)
    srv = crear_servidor_api(host=host, port=puerto_solicitado, fallback_puerto=fallback_puerto)
    puerto_activo = int(srv.server_address[1])
    ruta_guardada = _escribir_runtime(host, puerto_activo, ruta_runtime=ruta_runtime)
    aviso = (
        f" (puerto solicitado {puerto_solicitado} ocupado)"
        if puerto_solicitado not in (0, puerto_activo)
        else ""
    )
    detalle_rt = f" | runtime: {ruta_guardada}" if ruta_guardada else ""
    print(f"Guarda Tokens API escuchando en http://{host}:{puerto_activo}{aviso}{detalle_rt}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        _limpiar_runtime(ruta_runtime=ruta_runtime)
