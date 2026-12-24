# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from guarda_tokens.api import crear_servidor_api
from guarda_tokens.auditor import clasificar_comando, generar_informe_compacto, indexar_transcripts
from guarda_tokens.herramientas_ahorro import (
    buscar_json,
    consulta_sqlite_compacta,
    mapa_simbolos,
    resumen_log,
    verificar_rapido,
)


class TestGuardaTokens(unittest.TestCase):
    def test_mapa_simbolos_python_y_js(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            py = Path(tmp) / "ejemplo.py"
            py.write_text("class Foo:\n    pass\n\ndef bar():\n    return 1\n", encoding="utf-8")
            res = mapa_simbolos(py)
            self.assertTrue(res["ok"])
            self.assertEqual([s["nombre"] for s in res["simbolos"]], ["Foo", "bar"])

            js = Path(tmp) / "ejemplo.js"
            js.write_text("export function hola() {}\nclass Caja {}\n", encoding="utf-8")
            res_js = mapa_simbolos(js)
            self.assertTrue(res_js["ok"])
            self.assertEqual([s["nombre"] for s in res_js["simbolos"]], ["hola", "Caja"])

    def test_buscar_json_y_resumen_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "demo.py"
            f.write_text("valor = 42\n# marcador especial\n", encoding="utf-8")
            res = buscar_json(tmp, "marcador")
            self.assertTrue(res["ok"])
            self.assertEqual(res["total"], 1)
            self.assertEqual(res["hits"][0]["linea"], 2)

            log = Path(tmp) / "app.log"
            log.write_text("INFO inicio\nWARNING lento\nERROR fallo\n", encoding="utf-8")
            rl = resumen_log(log, lineas=2)
            self.assertTrue(rl["ok"])
            self.assertEqual(rl["errores"], 1)
            self.assertEqual(rl["avisos"], 1)

    def test_verificar_rapido_y_clasificacion(self) -> None:
        self.assertEqual(clasificar_comando("python -m unittest discover -s tests -p test_a.py")[0], "python:unittest")
        self.assertEqual(clasificar_comando("python -m py_compile a.py")[0], "python:py_compile")
        self.assertEqual(clasificar_comando("git status --short")[0], "git:status")
        with tempfile.TemporaryDirectory() as tmp:
            py = Path(tmp) / "ok.py"
            py.write_text("def sumar(a, b):\n    return a + b\n", encoding="utf-8")
            res = verificar_rapido(archivos_py=[str(py)])
            self.assertTrue(res["ok"])

    def test_auditor_sqlite_y_sql_compacto(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            log_dir = brain / "conv-1" / ".system_generated" / "logs"
            log_dir.mkdir(parents=True)
            evs = [
                {"type": "USER_INPUT", "created_at": "2026-12-24T10:00:00Z", "content": "<USER_REQUEST>Hola</USER_REQUEST>"},
                {
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-24T10:00:01Z",
                    "model": "gemini-test",
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "cache_read_tokens": 500,
                    "tool_calls": [{"name": "read_file", "arguments": {"Path": "D:/repo/a.py"}}],
                },
                {"type": "GENERIC", "created_at": "2026-12-24T10:00:02Z", "content": "contenido" * 10},
            ]
            (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in evs), encoding="utf-8")
            db = Path(tmp) / "hist.db"
            res = indexar_transcripts(dir_brain=brain, ruta_db=db)
            self.assertEqual(res["conversaciones"], 1)
            self.assertEqual(res["input_tokens_real"], 100)
            self.assertEqual(res["cache_read_tokens_real"], 500)

            rep = generar_informe_compacto(db)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["top_patrones"][0]["categoria"], "read_file")

            q_ok = consulta_sqlite_compacta(db, "SELECT conversation_id FROM conversaciones;")
            self.assertTrue(q_ok["ok"])
            q_bad = consulta_sqlite_compacta(db, "DROP TABLE conversaciones;")
            self.assertFalse(q_bad["ok"])

    def test_api_health(self) -> None:
        srv = crear_servidor_api(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["servicio"], "guarda-tokens")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
