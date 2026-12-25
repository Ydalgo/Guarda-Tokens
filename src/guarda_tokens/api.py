# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""API HTTP JSON local ligera de Guarda Tokens (`gt serve`) para Antigravity, OpenCode, etc."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from guarda_tokens import __version__
from guarda_tokens.actualizador import ejecutar_actualizacion
from guarda_tokens.arbol_motor import MotorArbolHibrido
from guarda_tokens.auditor import generar_informe_compacto, indexar_transcripts
from guarda_tokens.configuracion import (
    API_HOST_DEFECTO,
    API_PORT_DEFECTO,
    JOB_TIMEOUT_S_DEFECTO,
    SYNC_WAIT_MS_DEFECTO,
)
from guarda_tokens.ecosistema import diagnosticar_ecosistema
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
            path = (qs.get("path") or [""])[0]
            self._enviar_json(HTTPStatus.OK, mapa_simbolos(path))
            return
        if ruta == "/api/search":
            d = (qs.get("dir") or ["."])[0]
            pat = (qs.get("pattern") or [""])[0]
            lim = int((qs.get("limit") or ["25"])[0] or 25)
            self._enviar_json(HTTPStatus.OK, buscar_json(d, pat, limite=lim))
            return
        if ruta == "/api/log":
            path = (qs.get("path") or [""])[0]
            lineas = int((qs.get("lines") or ["25"])[0] or 25)
            self._enviar_json(HTTPStatus.OK, resumen_log(path, lineas=lineas))
            return
        if ruta == "/api/report":
            db_path = (qs.get("db_path") or [None])[0]
            lim = int((qs.get("limit") or ["12"])[0] or 12)
            self._enviar_json(HTTPStatus.OK, generar_informe_compacto(db_path, limite=lim))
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
            res = reparar_json(self._leer_texto())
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
            res = self.motor.ejecutar(nodo, payload)
            self._enviar_json(HTTPStatus.OK if res.get("ok", True) else HTTPStatus.BAD_REQUEST, res)
            return
        if ruta == "/api/job":
            nodo = str(body.get("node") or "")
            payload = body.get("payload") if "payload" in body else {}
            res = self.gestor_jobs.ejecutar_o_encolar(
                lambda: self.motor.ejecutar(nodo, payload),
                nodo=nodo,
                conversation_id=str(body.get("conversation_id") or ""),
                etiqueta_prompt=str(body.get("etiqueta_prompt") or ""),
                sync_wait_ms=int(body.get("sync_wait_ms") or SYNC_WAIT_MS_DEFECTO),
                timeout_s=int(body.get("timeout_s") or JOB_TIMEOUT_S_DEFECTO),
            )
            status = HTTPStatus.ACCEPTED if res.get("http_status") == 202 else HTTPStatus.OK
            self._enviar_json(status, res)
            return

        if ruta == "/api/update":
            res = ejecutar_actualizacion(
                check_only=bool(body.get("check_only", True)),
                pull=bool(body.get("pull", True)),
                update_integrations=bool(body.get("update_integrations", True)),
                install_missing=bool(body.get("install_missing", False)),
                sync_ecosystem=bool(body.get("sync_ecosystem", False)),
                tools_dir=body.get("tools_dir"),
            )
            self._enviar_json(HTTPStatus.OK if res.get("ok", True) else HTTPStatus.BAD_REQUEST, res)
            return
        if ruta == "/api/verify":
            res = verificar_rapido(
                archivos_py=body.get("py"),
                archivos_js=body.get("js"),
                unittest_dir=body.get("unittest_dir"),
                unittest_pattern=body.get("unittest_pattern"),
                python_bin=body.get("python_bin"),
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
            res = consulta_sqlite_compacta(
                ruta_db=str(body.get("db_path") or ""),
                query=str(body.get("query") or ""),
                limite=int(body.get("limit") or 20),
            )
            self._enviar_json(HTTPStatus.OK, res)
            return

        self._enviar_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Ruta no encontrada: {ruta}"})


def crear_servidor_api(host: str = API_HOST_DEFECTO, port: int = API_PORT_DEFECTO) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, int(port)), HandlerGuardaTokens)


def iniciar_servidor_api(host: str = API_HOST_DEFECTO, port: int = API_PORT_DEFECTO) -> None:
    srv = crear_servidor_api(host=host, port=port)
    print(f"Guarda Tokens API escuchando en http://{host}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
