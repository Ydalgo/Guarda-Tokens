# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Bateria de pruebas de integracion end-to-end (CLI `gt` + API HTTP real)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SRC = RAIZ / "src"
sys.path.insert(0, str(SRC))

from guarda_tokens.api import HandlerGuardaTokens, crear_servidor_api
from guarda_tokens.arbol_motor import MotorArbolHibrido
from guarda_tokens.jobs import GestorJobs


def _env_cli() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    return env


def _run_gt(*args: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-m", "guarda_tokens.cli", *args],
        capture_output=True,
        text=True,
        env=_env_cli(),
        timeout=15,
    )
    return proc.returncode, json.loads(proc.stdout)


def _http_json(url: str, method: str = "GET", body: bytes | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class TestIntegracionE2E(unittest.TestCase):
    def test_cli_comandos_principales(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "modulo.py"
            f.write_text("def alpha():\n    return 1\n\ndef beta():\n    return 2\n", encoding="utf-8")

            rc, deps = _run_gt("deps")
            self.assertEqual(rc, 0)
            self.assertTrue(deps["ok"])
            self.assertEqual(deps["dependencias_obligatorias"], [])

            rc, tr = _run_gt("tree", str(root), "--depth", "2", "--limit", "20")
            self.assertEqual(rc, 0)
            self.assertEqual(tr["items"], ["modulo.py"])

            rc, r1 = _run_gt("read", str(f), "--start", "1", "--end", "2")
            self.assertEqual(rc, 0)
            self.assertFalse(r1["sin_cambios"])
            etag = r1["etag"]

            rc, r2 = _run_gt("read", str(f), "--start", "1", "--end", "2", "--etag", etag)
            self.assertEqual(rc, 0)
            self.assertTrue(r2["sin_cambios"])

            rc, fmt = _run_gt("format-json", "```json\n{'k': True,}\n```")
            self.assertEqual(rc, 0)
            self.assertTrue(fmt["reparado"])
            self.assertEqual(fmt["data"], {"k": True})

            rc, sym = _run_gt("node", "code.symbols", f"{{'path': {repr(str(f))},}}")
            self.assertEqual(rc, 0)
            self.assertEqual([s["nombre"] for s in sym["simbolos"]], ["alpha", "beta"])

    def test_cli_read_utf8_con_emoji_en_cp1252(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "emoji.md"
            f.write_text("Estado: ✅ Operativo — 🚀\n", encoding="utf-8")
            env = _env_cli()
            env["PYTHONUTF8"] = "0"
            env["PYTHONIOENCODING"] = "cp1252"
            proc = subprocess.run(
                [sys.executable, "-m", "guarda_tokens.cli", "read", str(f), "--start", "1", "--end", "5"],
                capture_output=True,
                env=env,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", errors="replace"))
            data = json.loads(proc.stdout.decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertIn("✅", data["contenido"])

    def test_api_http_nodos_etag_json_reparado_y_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "demo.py"
            f.write_text("x = 1\ny = 2\n", encoding="utf-8")

            HandlerGuardaTokens.gestor_jobs = GestorJobs(dir_jobs=root / "jobs")
            HandlerGuardaTokens.motor = MotorArbolHibrido(gestor_jobs=HandlerGuardaTokens.gestor_jobs)
            srv = crear_servidor_api(host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"

                st, nodes = _http_json(f"{base}/api/nodes")
                self.assertEqual(st, 200)
                self.assertIn("fs.read", nodes["nodos"])
                self.assertIn("git.gtm", nodes["nodos"])
                self.assertIn("job.inbox", nodes["nodos"])

                # Reparacion automatica de JSON por HTTP
                raw_bad = b"```json\n{'node': 'fs.read', 'payload': {'path': '" + str(f).replace("\\", "/").encode("utf-8") + b"', 'start': 1, 'end': 2,},}\n```"
                st, r1 = _http_json(f"{base}/api/node", method="POST", body=raw_bad)
                self.assertEqual(st, 200)
                self.assertFalse(r1["sin_cambios"])

                # Segunda lectura via HTTP -> cache ETag compartida en el servidor
                body2 = json.dumps({"node": "fs.read", "payload": {"path": str(f), "start": 1, "end": 2}}).encode("utf-8")
                st, r2 = _http_json(f"{base}/api/node", method="POST", body=body2)
                self.assertEqual(st, 200)
                self.assertTrue(r2["sin_cambios"])

                st, tel = _http_json(f"{base}/api/telemetry")
                self.assertEqual(st, 200)
                self.assertEqual(tel["telemetria"]["fs.read"]["llamadas"], 2)
                self.assertEqual(tel["telemetria"]["fs.read"]["cache_hits"], 1)

                # POST /api/format-json
                st, fmt = _http_json(f"{base}/api/format-json", method="POST", body=b"{'ok': True,}")
                self.assertEqual(st, 200)
                self.assertTrue(fmt["reparado"])

                # POST /api/job rapido -> 200 OK
                job_body = json.dumps({"node": "deps.check", "etiqueta_prompt": "check_deps", "sync_wait_ms": 2000}).encode("utf-8")
                st, jr = _http_json(f"{base}/api/job", method="POST", body=job_body)
                self.assertEqual(st, 200)
                self.assertEqual(jr["estado"], "ok")

                # GET /api/jobs/inbox
                st, inb = _http_json(f"{base}/api/jobs/inbox")
                self.assertEqual(st, 200)
                self.assertTrue(inb["ok"])
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
