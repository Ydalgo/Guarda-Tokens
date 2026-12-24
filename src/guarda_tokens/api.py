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
from guarda_tokens.auditor import generar_informe_compacto, indexar_transcripts
from guarda_tokens.herramientas_ahorro import (
    buscar_json,
    consulta_sqlite_compacta,
    mapa_simbolos,
    resumen_log,
    verificar_rapido,
)


class HandlerGuardaTokens(BaseHTTPRequestHandler):
    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def _enviar_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _leer_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        ruta = parsed.path

        if ruta == "/api/health":
            self._enviar_json(HTTPStatus.OK, {"ok": True, "servicio": "guarda-tokens", "version": __version__})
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

        self._enviar_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Ruta no encontrada: {ruta}"})

    def do_POST(self) -> None:
        ruta = urlparse(self.path).path
        try:
            body = self._leer_body()
        except Exception as exc:
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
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
            res = indexar_transcripts(
                dir_brain=body.get("brain_dir"),
                ruta_db=body.get("db_path"),
                filtro_proyecto=body.get("project_filter"),
            )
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


def crear_servidor_api(host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, int(port)), HandlerGuardaTokens)


def iniciar_servidor_api(host: str = "127.0.0.1", port: int = 8787) -> None:
    srv = crear_servidor_api(host=host, port=port)
    print(f"Guarda Tokens API escuchando en http://{host}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
