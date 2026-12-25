# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
# Aisla la BD real de estadisticas durante la ejecucion de la suite de pruebas.
os.environ["GT_STATS_ENABLED"] = "0"

from unittest.mock import patch

from guarda_tokens.actualizador import (
    REPOS_ECOSISTEMA,
    auto_sincronizar_integraciones_si_desactualizadas,
    ejecutar_actualizacion,
    gestion_pilar,
    sincronizar_integraciones,
)
from guarda_tokens.adaptadores import listar_adaptadores, obtener_adaptador
from guarda_tokens.almacen_crudo import (
    ingestar_archivo,
    inicializar_almacen_crudo,
    resumen_almacen_crudo,
)
from guarda_tokens.api import (
    _escribir_runtime,
    _limpiar_runtime,
    crear_servidor_api,
    leer_runtime_api,
    obtener_url_api_activa,
)
from guarda_tokens.arbol_motor import MotorArbolHibrido, listar_arbol_compacto
from guarda_tokens.configuracion import abrir_sqlite_ro, sha256_texto
from guarda_tokens.dependencias import (
    DEPENDENCIAS_EXTERNAS_OBLIGATORIAS,
    MODULOS_INTERNOS,
    verificar_dependencias,
)
from guarda_tokens.ecosistema import (
    SCHEMA_ECOSISTEMA,
    diagnosticar_ecosistema,
    envolver_salida,
    obtener_version_info,
)
from guarda_tokens.jobs import GestorJobs, formatear_prompt_retorno
from guarda_tokens.json_reparador import reparar_json, validar_esquema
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

            # Autodeteccion de src/ y soporte de pythonpath explicito en unittest
            proj = Path(tmp) / "proj"
            (proj / "src").mkdir(parents=True)
            (proj / "tests").mkdir(parents=True)
            extra = Path(tmp) / "extra_lib"
            extra.mkdir()
            (proj / "src" / "mi_pkg_gt.py").write_text("VALOR = 42\n", encoding="utf-8")
            (extra / "mi_extra_gt.py").write_text("EXTRA = 7\n", encoding="utf-8")
            (proj / "tests" / "test_mi_pkg_gt.py").write_text(
                "import unittest\n"
                "import mi_pkg_gt\n"
                "import mi_extra_gt\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(mi_pkg_gt.VALOR + mi_extra_gt.EXTRA, 49)\n",
                encoding="utf-8",
            )
            res_ut = verificar_rapido(
                unittest_dir=str(proj / "tests"),
                unittest_pattern="test_*.py",
                pythonpath=[str(extra)],
            )
            self.assertTrue(res_ut["ok"], msg=str(res_ut))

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

    def test_auditor_privacy_strict_y_hashes_locales(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            log_dir = brain / "conv-secreta-123" / ".system_generated" / "logs"
            log_dir.mkdir(parents=True)
            prompt_privado = "Clave del cliente ACME: token_super_secreto_999"
            evs = [
                {
                    "type": "USER_INPUT",
                    "created_at": "2026-12-24T11:00:00Z",
                    "content": f"<USER_REQUEST>{prompt_privado}</USER_REQUEST>",
                },
                {
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-24T11:00:01Z",
                    "model": "gemini-test",
                    "input_tokens": 120,
                    "output_tokens": 30,
                    "cache_read_tokens": 400,
                    "tool_calls": [
                        {
                            "name": "read_file",
                            "arguments": {"Path": "D:/clientes/acme/cliente_secreto.py"},
                        },
                        {
                            "name": "run_command",
                            "arguments": {
                                "CommandLine": "rg token_super_secreto cliente_secreto.py",
                                "toolSummary": "Buscar token secreto de ACME",
                            },
                        },
                    ],
                },
                {"type": "GENERIC", "created_at": "2026-12-24T11:00:02Z", "content": "a" * 80},
                {"type": "GENERIC", "created_at": "2026-12-24T11:00:03Z", "content": "b" * 40, "exit_code": 0},
            ]
            (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in evs), encoding="utf-8")
            db = Path(tmp) / "hist_priv.db"

            res = indexar_transcripts(
                dir_brain=brain,
                ruta_db=db,
                privacy_strict=True,
                sal_privacidad="sal-prueba-fija",
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["privacy_strict"])
            self.assertEqual(res["origen"], "antigravity")
            self.assertEqual(res["input_tokens_real"], 120)
            self.assertEqual(res["cache_read_tokens_real"], 400)

            rep = generar_informe_compacto(db)
            self.assertTrue(rep["ok"])
            self.assertTrue(rep["privacy_strict"])
            self.assertEqual(rep["origenes"], ["antigravity"])
            self.assertNotIn("cliente_secreto", json.dumps(rep))
            self.assertNotIn("acme", json.dumps(rep).lower())

            q_conv = consulta_sqlite_compacta(db, "SELECT conversation_id, origen FROM conversaciones;")
            self.assertTrue(q_conv["ok"])
            conv_id_guardado = q_conv["filas"][0]["conversation_id"]
            self.assertTrue(conv_id_guardado.startswith("conv#"))
            self.assertNotIn("conv-secreta-123", conv_id_guardado)

            q_turnos = consulta_sqlite_compacta(db, "SELECT prompt_texto, prompt_chars FROM turnos_prompt;")
            self.assertEqual(q_turnos["filas"][0]["prompt_texto"], "")
            self.assertEqual(q_turnos["filas"][0]["prompt_chars"], len(prompt_privado))

            q_acc = consulta_sqlite_compacta(
                db,
                "SELECT herramienta, categoria_fina, objetivo, resumen, comando_o_ruta FROM acciones_herramientas ORDER BY id;",
            )
            read_row, cmd_row = q_acc["filas"]
            self.assertTrue(read_row["objetivo"].startswith("arch#") and read_row["objetivo"].endswith(".py"))
            self.assertEqual(read_row["resumen"], "")
            self.assertEqual(read_row["comando_o_ruta"], "")
            self.assertEqual(cmd_row["categoria_fina"], "search:.py")
            self.assertNotIn("cliente_secreto", cmd_row["objetivo"])
            self.assertEqual(cmd_row["resumen"], "")
            self.assertEqual(cmd_row["comando_o_ruta"], "")

    def test_interfaz_adaptadores_multi_agente(self) -> None:
        adaptadores = {a["nombre"]: a for a in listar_adaptadores()}
        self.assertTrue(adaptadores["antigravity"]["implementado"])
        self.assertTrue(adaptadores["opencode"]["implementado"])
        self.assertFalse(adaptadores["claude_code"]["implementado"])

        with self.assertRaises(NotImplementedError):
            list(obtener_adaptador("claude_code").iterar_sesiones())
        with self.assertRaises(ValueError):
            obtener_adaptador("inexistente")

    def test_adaptador_opencode_real_y_exclusion_sensibles(self) -> None:
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            oc_db = root / "opencode.db"
            c = sqlite3.connect(str(oc_db))
            c.executescript(
                """
                CREATE TABLE session_v2 (
                    id TEXT PRIMARY KEY,
                    directory TEXT,
                    title TEXT,
                    model TEXT,
                    tokens_input INTEGER,
                    tokens_output INTEGER,
                    tokens_cache_read INTEGER,
                    time_created TEXT
                );
                CREATE TABLE session_part (
                    session_id TEXT,
                    ordinal INTEGER,
                    type TEXT,
                    data TEXT,
                    time_created TEXT
                );
                CREATE TABLE credential (id TEXT PRIMARY KEY, secret TEXT);
                """
            )
            c.execute(
                "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
                (
                    "ses-1",
                    "D:/clientes/acme",
                    "Titulo privado",
                    json.dumps({"id": "deepseek-test", "providerID": "opencode"}),
                    300,
                    40,
                    1200,
                    "2026-12-25T01:00:00Z",
                ),
            )
            c.execute(
                "INSERT INTO session_part VALUES (?, ?, ?, ?, ?);",
                ("ses-1", 1, "text", json.dumps({"text": "Prompt secreto de OpenCode"}), "2026-12-25T01:00:01Z"),
            )
            c.execute(
                "INSERT INTO session_part VALUES (?, ?, ?, ?, ?);",
                (
                    "ses-1",
                    2,
                    "tool",
                    json.dumps({"tool": "read", "state": {"input": {"filePath": "D:/clientes/acme/clave.py"}, "output": "x" * 90}}),
                    "2026-12-25T01:00:02Z",
                ),
            )
            c.execute(
                "INSERT INTO session_part VALUES (?, ?, ?, ?, ?);",
                (
                    "ses-1",
                    3,
                    "tool",
                    json.dumps({"tool": "shell", "state": {"input": {"command": "pytest tests/test_a.py"}, "output": "1 passed"}}),
                    "2026-12-25T01:00:03Z",
                ),
            )
            c.execute("INSERT INTO credential VALUES ('k1', 'secreto-no-copiar');")
            c.commit()
            c.close()

            # 1. Adaptador OpenCode + privacy_strict
            aud_db = root / "aud_oc.db"
            res = indexar_transcripts(
                dir_brain=oc_db,
                ruta_db=aud_db,
                origen="opencode",
                privacy_strict=True,
                sal_privacidad="sal-oc",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["origen"], "opencode")
            self.assertEqual(res["conversaciones"], 1)
            self.assertEqual(res["input_tokens_real"], 300)
            self.assertEqual(res["output_tokens_real"], 40)
            self.assertEqual(res["cache_read_tokens_real"], 1200)

            rep = generar_informe_compacto(aud_db)
            self.assertTrue(rep["privacy_strict"])
            self.assertEqual(rep["origenes"], ["opencode"])
            self.assertNotIn("clave.py", json.dumps(rep))
            self.assertNotIn("acme", json.dumps(rep).lower())

            # 2. Almacen crudo con excluir_sensibles=True omite tabla credential
            raw_db = root / "raw.db"
            rc = sqlite3.connect(str(raw_db))
            inicializar_almacen_crudo(rc)
            ingestar_archivo(rc, "opencode", oc_db, excluir_sensibles=True)
            rc.commit()
            creds = rc.execute("SELECT COUNT(*) FROM eventos_crudos WHERE tabla_o_seccion='credential';").fetchone()[0]
            ses = rc.execute("SELECT COUNT(*) FROM eventos_crudos WHERE tabla_o_seccion='session_v2';").fetchone()[0]
            rc.close()
            self.assertEqual(creds, 0)
            self.assertEqual(ses, 1)

    def test_informe_ahorro_estimado_por_nodo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            log_dir = brain / "conv-ahorro" / ".system_generated" / "logs"
            log_dir.mkdir(parents=True)
            evs = [
                {"type": "USER_INPUT", "created_at": "2026-12-25T02:00:00Z", "content": "<USER_REQUEST>Prueba</USER_REQUEST>"},
                {
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-25T02:00:01Z",
                    "model": "gemini-test",
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "cache_read_tokens": 500,
                    "tool_calls": [
                        {"name": "read_file", "arguments": {"Path": "D:/repo/a.py"}},
                        {"name": "read_file", "arguments": {"Path": "D:/repo/a.py"}},
                        {"name": "manage_task", "arguments": {"Action": "status"}},
                        {"name": "run_command", "arguments": {"CommandLine": "python -m unittest discover -s tests"}},
                    ],
                },
                {"type": "GENERIC", "created_at": "2026-12-25T02:00:02Z", "content": "x" * 2000},
                {"type": "GENERIC", "created_at": "2026-12-25T02:00:03Z", "content": "x" * 2000},
                {"type": "GENERIC", "created_at": "2026-12-25T02:00:04Z", "content": "running"},
                {"type": "GENERIC", "created_at": "2026-12-25T02:00:05Z", "content": "t" * 2400},
            ]
            (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in evs), encoding="utf-8")
            db = Path(tmp) / "aud.db"
            indexar_transcripts(dir_brain=brain, ruta_db=db, privacy_strict=True, sal_privacidad="s")
            rep = generar_informe_compacto(db)
            ah = rep["ahorro_estimado"]
            self.assertEqual(ah["relecturas_evitables"], 1)
            self.assertEqual(ah["pct_relecturas"], 50.0)
            self.assertEqual(ah["polling_evitable"], 1)
            self.assertGreater(ah["tokens_evitables_est"], 0)
            self.assertIn("fs.read", ah["por_nodo"])
            self.assertIn("test.verify", ah["por_nodo"])
            self.assertIn("job.inbox", ah["por_nodo"])

    def test_almacen_crudo_multiformato_e_idempotente(self) -> None:
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_cruda = root / "almacen_crudo.db"

            # 1. JSONL de Antigravity
            jl = root / "transcript.jsonl"
            jl.write_text(
                json.dumps(
                    {
                        "type": "PLANNER_RESPONSE",
                        "created_at": "2026-12-25T00:00:00Z",
                        "model": "gemini-test",
                        "input_tokens": 55,
                        "output_tokens": 12,
                        "cache_read_tokens": 200,
                        "extra_campo": "valor_crudo_preservado",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            # 2. JSON array
            js_arr = root / "mensajes.json"
            js_arr.write_text(json.dumps([{"role": "user", "text": "hola"}]), encoding="utf-8")

            # 3. Log plano
            lg = root / "app.log"
            lg.write_text("INFO linea 1\nERROR linea 2\n", encoding="utf-8")

            # 4. SQLite externo
            ext_db = root / "externa.db"
            c_ext = sqlite3.connect(str(ext_db))
            c_ext.execute("CREATE TABLE session (id TEXT PRIMARY KEY, modelID TEXT, input_tokens INTEGER);")
            c_ext.execute("INSERT INTO session VALUES ('s1', 'modelo-x', 99);")
            c_ext.commit()
            c_ext.close()

            conn = sqlite3.connect(str(db_cruda))
            inicializar_almacen_crudo(conn)
            r1 = ingestar_archivo(conn, "antigravity", jl)
            r2 = ingestar_archivo(conn, "deepseek_harness", js_arr)
            r3 = ingestar_archivo(conn, "opencode", lg)
            r4 = ingestar_archivo(conn, "opencode", ext_db)
            conn.commit()

            self.assertEqual(r1["insertados"], 1)
            self.assertEqual(r2["insertados"], 1)
            self.assertEqual(r3["insertados"], 2)
            self.assertEqual(r4["insertados"], 1)

            # Re-ingesta idempotente (sin duplicar)
            r1_dup = ingestar_archivo(conn, "antigravity", jl)
            r4_dup = ingestar_archivo(conn, "opencode", ext_db)
            self.assertTrue(r1_dup.get("sin_cambios"))
            self.assertTrue(r4_dup.get("sin_cambios"))

            # Verificar preservacion de payload crudo y DDL
            ev = conn.execute(
                "SELECT modelo, input_tokens, cache_read_tokens, payload_crudo FROM eventos_crudos WHERE agente='antigravity';"
            ).fetchone()
            self.assertEqual(ev[0], "gemini-test")
            self.assertEqual(ev[1], 55)
            self.assertEqual(ev[2], 200)
            self.assertIn("valor_crudo_preservado", ev[3])

            ddl = conn.execute(
                "SELECT nombre_objeto, sql_ddl, filas_estimadas FROM esquemas_sqlite WHERE nombre_objeto='session';"
            ).fetchone()
            self.assertEqual(ddl[0], "session")
            self.assertIn("CREATE TABLE session", ddl[1])
            self.assertEqual(ddl[2], 1)
            conn.close()

            resumen = resumen_almacen_crudo(db_cruda)
            self.assertTrue(resumen["ok"])
            self.assertEqual(resumen["total_eventos_crudos"], 5)
            self.assertEqual(resumen["total_objetos_esquema"], 1)

    def test_configuracion_y_registro_dependencias(self) -> None:
        self.assertEqual(DEPENDENCIAS_EXTERNAS_OBLIGATORIAS, ())
        self.assertIn("configuracion", MODULOS_INTERNOS)
        self.assertIn("dependencias", MODULOS_INTERNOS)
        self.assertIn("almacen_crudo", MODULOS_INTERNOS)
        dep = verificar_dependencias()
        self.assertTrue(dep["ok"])
        self.assertEqual(dep["dependencias_obligatorias"], [])
        self.assertIn("gtm", dep["opcionales"])
        self.assertIn("norma", dep["opcionales"])
        self.assertIn("ecosistema", MODULOS_INTERNOS)
        self.assertEqual(len(sha256_texto("prueba")), 64)
        self.assertTrue(callable(abrir_sqlite_ro))

    def test_ecosistema_contrato_unificado_y_doctor(self) -> None:
        ok_env = envolver_salida({"ok": True, "valor": 1}, comando="deps")
        self.assertEqual(ok_env["schema"], SCHEMA_ECOSISTEMA)
        self.assertTrue(ok_env["ok"])
        self.assertEqual(ok_env["command"], "deps")
        self.assertEqual(ok_env["data"]["valor"], 1)

        err_env = envolver_salida({"ok": False, "error": "fallo", "sugerencia": "revisar"}, comando="read")
        self.assertEqual(err_env["schema"], SCHEMA_ECOSISTEMA)
        self.assertFalse(err_env["ok"])
        self.assertEqual(err_env["error"]["code"], "GT_ERROR")
        self.assertEqual(err_env["error"]["message"], "fallo")

        ver = obtener_version_info()
        self.assertTrue(ver["ok"])
        self.assertEqual(ver["schema"], SCHEMA_ECOSISTEMA)
        self.assertIn("gtm", ver["ecosistema"])
        self.assertIn("norma", ver["ecosistema"])

        doc = diagnosticar_ecosistema()
        self.assertEqual(doc["schema"], SCHEMA_ECOSISTEMA)
        self.assertIn("gtm", doc["herramientas"])
        self.assertIn("norma", doc["herramientas"])
        self.assertIn("rutas", doc)

        motor = MotorArbolHibrido()
        self.assertIn("norma.run", motor.listar_nodos())
        self.assertIn("eco.doctor", motor.listar_nodos())
        bad_norma = motor.ejecutar("norma.run", {"args": "estado"})
        self.assertFalse(bad_norma["ok"])
        eco_res = motor.ejecutar("eco.doctor", {})
        self.assertEqual(eco_res["schema"], SCHEMA_ECOSISTEMA)
        self.assertIn("eco.update", motor.listar_nodos())

    def test_actualizador_integraciones_y_pilares_faltantes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            home = Path(tmp) / "home"
            tools_dir = Path(tmp) / "tools"

            # Plantilla falsa para antigravity y opencode
            p_ag = root / "recursos/integraciones/antigravity/AGENTS_RULE.md"
            p_ag.parent.mkdir(parents=True)
            p_ag.write_text("# Regla GT Antigravity\n", encoding="utf-8")

            # Solo antigravity esta detectado en este home simulado
            (home / ".gemini").mkdir(parents=True)

            # 1. check_only no crea archivos
            chk = sincronizar_integraciones(root, home=home, check_only=True)
            ag_chk = next(x for x in chk if x["agente"] == "antigravity")
            self.assertTrue(ag_chk["detectado"])
            self.assertFalse(ag_chk["instalado"])
            self.assertFalse(Path(ag_chk["destino"]).exists())

            # 2. Primera sincronizacion instala el plugin nativo (plugin.json + SKILL.md + rules/AGENTS.md)
            s1 = sincronizar_integraciones(root, home=home, check_only=False)
            ag_s1 = next(x for x in s1 if x["agente"] == "antigravity")
            self.assertEqual(ag_s1["accion"], "actualizado")
            self.assertEqual(ag_s1["formato"], "antigravity-plugin")
            self.assertTrue(Path(ag_s1["destino"]).is_file())
            self.assertTrue((home / ".gemini/config/plugins/guarda-tokens/plugin.json").is_file())
            self.assertTrue((home / ".gemini/config/plugins/guarda-tokens/rules/AGENTS.md").is_file())
            oc_s1 = next(x for x in s1 if x["agente"] == "opencode")
            self.assertEqual(oc_s1["accion"], "omitido")

            # 3. Segunda sincronizacion es idempotente
            s2 = sincronizar_integraciones(root, home=home, check_only=False)
            ag_s2 = next(x for x in s2 if x["agente"] == "antigravity")
            self.assertEqual(ag_s2["accion"], "sin_cambios")

            # 4. Herramientas opcionales faltantes no se clonan ni instalan automaticamente
            self.assertIn("gtm", REPOS_ECOSISTEMA)
            self.assertIn("norma", REPOS_ECOSISTEMA)
            llamadas: list[list[str]] = []

            def _fake_run(args, *, cwd=None, timeout_s=60):
                llamadas.append(list(args))
                return 0, "ok", ""

            with patch("guarda_tokens.actualizador.shutil.which", return_value=None):
                p_chk = gestion_pilar("norma", tools_dir=tools_dir, check_only=True)
                self.assertTrue(p_chk["ok"])
                self.assertFalse(p_chk["instalada"])
                self.assertEqual(p_chk["estado"], "no_instalada")
                self.assertEqual(p_chk["accion"], "ninguna")

                with patch("guarda_tokens.actualizador._run_cmd", side_effect=_fake_run):
                    p_apply = gestion_pilar(
                        "norma",
                        tools_dir=tools_dir,
                        check_only=False,
                    )
                self.assertTrue(p_apply["ok"])
                self.assertFalse(p_apply["instalada"])
                self.assertEqual(p_apply["accion"], "ninguna")
                self.assertEqual(llamadas, [])

            # 5. ejecutar_actualizacion en modo check sin pull (aislado sin red)
            with patch("guarda_tokens.actualizador.shutil.which", return_value=None):
                res = ejecutar_actualizacion(
                    project_root=root,
                    check_only=True,
                    pull=False,
                    update_integrations=True,
                    home=home,
                    tools_dir=Path(tmp) / "tools_clean",
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["modo"], "check")
            self.assertIn("gtm", res["pilares"])
            self.assertIn("norma", res["pilares"])

    def test_plantillas_integracion_no_exigen_ni_descargan_norma_o_gtm(self) -> None:
        raiz = Path(__file__).resolve().parents[1]
        plantillas = (
            "recursos/integraciones/antigravity/AGENTS_RULE.md",
            "recursos/integraciones/opencode/AGENTS.md",
            "recursos/integraciones/codex/AGENTS.md",
            "recursos/integraciones/claude_code/CLAUDE.md",
        )
        for rel in plantillas:
            texto = (raiz / rel).read_text(encoding="utf-8")
            texto_lower = texto.lower()
            self.assertIn("gt", texto_lower, f"Falta gt en {rel}")
            self.assertIn("opcional", texto_lower, f"Falta marcar norma/gtm como opcionales en {rel}")
            self.assertNotIn("--install-missing", texto_lower, f"No debe mencionar --install-missing en {rel}")
            self.assertNotIn("norma` obligatorio", texto_lower, f"norma no debe ser obligatorio en {rel}")
            self.assertNotIn("gtm` obligatorio", texto_lower, f"gtm no debe ser obligatorio en {rel}")
            self.assertNotIn("triada obligatoria", texto_lower, f"No debe exigir triada obligatoria en {rel}")
            self.assertNotIn("prioriza `gt`", texto_lower, f"Lenguaje debil encontrado en {rel}")

    def test_auto_sincronizar_integraciones_al_detectar_actualizacion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            home = Path(tmp) / "home"
            (root / "src/guarda_tokens").mkdir(parents=True)
            (root / "src/guarda_tokens/__init__.py").write_text('__version__ = "9.9.9"\n', encoding="utf-8")

            p_ag = root / "recursos/integraciones/antigravity/AGENTS_RULE.md"
            p_ag.parent.mkdir(parents=True)
            p_ag.write_text("# Regla triada Antigravity\n", encoding="utf-8")

            p_oc = root / "recursos/integraciones/opencode/AGENTS.md"
            p_oc.parent.mkdir(parents=True)
            p_oc.write_text("# Regla triada OpenCode\n", encoding="utf-8")

            (home / ".gemini").mkdir(parents=True)
            (home / ".config/opencode").mkdir(parents=True)

            # Con GT_NO_AUTO_INTEGRATIONS=1 no escribe nada
            with patch.dict(os.environ, {"GT_NO_AUTO_INTEGRATIONS": "1"}):
                omitido = auto_sincronizar_integraciones_si_desactualizadas(root, home=home)
            self.assertEqual(omitido, [])
            self.assertFalse((home / ".gemini/config/plugins/guarda-tokens/plugin.json").exists())

            # Sin opt-out, detecta que faltan/estan desactualizadas y autoactualiza usando version en disco
            s1 = auto_sincronizar_integraciones_si_desactualizadas(root, home=home)
            acciones = {x["agente"]: x["accion"] for x in s1}
            self.assertEqual(acciones.get("antigravity"), "actualizado")
            self.assertEqual(acciones.get("opencode"), "actualizado")
            plugin_txt = (home / ".gemini/config/plugins/guarda-tokens/plugin.json").read_text(encoding="utf-8")
            self.assertIn('"version": "9.9.9"', plugin_txt)

            # Segunda pasada es idempotente (sin_cambios)
            s2 = auto_sincronizar_integraciones_si_desactualizadas(root, home=home)
            acciones2 = {x["agente"]: x["accion"] for x in s2}
            self.assertEqual(acciones2.get("antigravity"), "sin_cambios")
            self.assertEqual(acciones2.get("opencode"), "sin_cambios")

    def test_json_reparador_y_esquema(self) -> None:
        raw = "Claro, aqui tienes:\n```json\n// comentario\n{'a': True, 'b': None,}\n```"
        res = reparar_json(raw)
        self.assertTrue(res["ok"])
        self.assertTrue(res["reparado"])
        self.assertEqual(res["data"], {"a": True, "b": None})
        self.assertIn("fence_md", res["cambios"])
        self.assertIn("coma_colgante", res["cambios"])

        bad = reparar_json("{clave_rota:::")
        self.assertFalse(bad["ok"])
        self.assertIn("sugerencia", bad)

        ok_esq = validar_esquema({"path": "x.py"}, requeridos=("path",), defaults={"limit": 10})
        self.assertTrue(ok_esq["ok"])
        self.assertEqual(ok_esq["data"]["limit"], 10)
        err_esq = validar_esquema({}, requeridos=("path",))
        self.assertFalse(err_esq["ok"])

    def test_arbol_motor_etag_tree_y_telemetria(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "demo.py"
            f.write_text("line1\nline2\nline3\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "ruido.js").write_text("x", encoding="utf-8")

            motor = MotorArbolHibrido()
            self.assertIn("git.gtm", motor.listar_nodos())
            self.assertIn("fs.read", motor.listar_nodos())

            # Entrada JSON reparada automaticamente + primera lectura
            r1 = motor.ejecutar("fs.read", "```json\n{'path': " + repr(str(f)) + ", 'start': 1, 'end': 2,}\n```")
            self.assertTrue(r1["ok"])
            self.assertFalse(r1["sin_cambios"])
            self.assertEqual(r1["contenido"], "line1\nline2")
            self.assertIn("json_reparado", r1)

            # Segunda lectura sin cambios -> cache hit ETag
            r2 = motor.ejecutar("fs.read", {"path": str(f), "start": 1, "end": 2})
            self.assertTrue(r2["ok"])
            self.assertTrue(r2["sin_cambios"])
            self.assertEqual(r2["etag"], r1["etag"])

            # Modificar archivo -> invalida ETag
            f.write_text("line1_mod\nline2\nline3\n", encoding="utf-8")
            r3 = motor.ejecutar("fs.read", {"path": str(f), "start": 1, "end": 2, "etag": r1["etag"]})
            self.assertTrue(r3["ok"])
            self.assertFalse(r3["sin_cambios"])
            self.assertEqual(r3["contenido"], "line1_mod\nline2")

            # fs.tree ignora node_modules
            tr = listar_arbol_compacto(root, max_depth=3, limite=20)
            self.assertTrue(tr["ok"])
            self.assertEqual(tr["items"], ["demo.py"])

            # Telemetria por nodo
            tel = motor.telemetria()
            self.assertEqual(tel["fs.read"]["llamadas"], 3)
            self.assertEqual(tel["fs.read"]["cache_hits"], 1)

            # git.gtm valida args como lista
            bad_git = motor.ejecutar("git.gtm", {"args": "status"})
            self.assertFalse(bad_git["ok"])

    def test_jobs_sync_202_bandeja_y_timeout(self) -> None:
        import time

        with tempfile.TemporaryDirectory() as tmp:
            gestor = GestorJobs(dir_jobs=Path(tmp) / "jobs")

            # 1. Tarea rapida -> 200 OK
            r_fast = gestor.ejecutar_o_encolar(
                lambda: {"ok": True, "resumen": "8 OK"},
                nodo="test.verify",
                conversation_id="c1",
                etiqueta_prompt="verificar_tests",
                sync_wait_ms=1000,
                timeout_s=5,
            )
            self.assertEqual(r_fast["http_status"], 200)
            self.assertTrue(r_fast["ok"])
            self.assertEqual(r_fast["resumen"], "8 OK")

            # 2. Tarea lenta -> 202 Accepted + FINALIZAR_TURNO + bandeja coalesced
            avisos = []
            r_slow = gestor.ejecutar_o_encolar(
                lambda: (time.sleep(0.15) or {"ok": True, "resumen": "ingesta_lista"}),
                nodo="audit.report",
                conversation_id="c1",
                etiqueta_prompt="ingesta_opencode",
                sync_wait_ms=30,
                timeout_s=5,
                on_finish=avisos.append,
            )
            self.assertEqual(r_slow["http_status"], 202)
            self.assertEqual(r_slow["estado"], "asincrono_no_bloqueante")
            self.assertEqual(r_slow["accion_agente"], "FINALIZAR_TURNO")
            self.assertFalse(r_slow["polling_permitido"])
            self.assertEqual(r_slow["etiqueta_prompt"], "ingesta_opencode")

            time.sleep(0.35)
            job_disk = gestor.obtener_job(r_slow["job_id"])
            self.assertIsNotNone(job_disk)
            self.assertEqual(job_disk["estado"], "ok")
            self.assertEqual(len(avisos), 1)
            self.assertIn(r_slow["job_id"], formatear_prompt_retorno(job_disk))
            self.assertIn("correlacion: ingesta_opencode", formatear_prompt_retorno(job_disk))

            bandeja = gestor.recoger_bandeja(conversation_id="c1", limpiar=True)
            self.assertEqual(bandeja["total"], 1)
            self.assertIn(r_slow["job_id"], bandeja["prompt_consolidado"])
            self.assertEqual(gestor.recoger_bandeja(conversation_id="c1")["total"], 0)

            # 3. Timeout duro (max_reintentos=0)
            r_to = gestor.ejecutar_o_encolar(
                lambda: (time.sleep(1.5) or {"ok": True}),
                nodo="test.verify",
                conversation_id="c2",
                etiqueta_prompt="tarea_colgada",
                sync_wait_ms=20,
                timeout_s=1,
            )
            self.assertEqual(r_to["http_status"], 202)
            time.sleep(1.25)
            job_to = gestor.obtener_job(r_to["job_id"])
            self.assertEqual(job_to["estado"], "timeout")
            self.assertEqual(job_to["max_reintentos"], 0)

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

    def test_api_fallback_puerto_ocupado_y_runtime_json(self) -> None:
        ocupante = crear_servidor_api(host="127.0.0.1", port=0, fallback_puerto=False)
        puerto_ocupado = ocupante.server_address[1]
        try:
            # Con fallback=False debe fallar si el puerto ya esta ocupado
            with self.assertRaises(OSError):
                crear_servidor_api(host="127.0.0.1", port=puerto_ocupado, fallback_puerto=False)

            # Con fallback=True debe adaptarse a otro puerto libre
            adaptado = crear_servidor_api(
                host="127.0.0.1",
                port=puerto_ocupado,
                fallback_puerto=True,
                max_intentos=5,
            )
            try:
                self.assertNotEqual(adaptado.server_address[1], puerto_ocupado)
                with tempfile.TemporaryDirectory() as tmp:
                    rt_path = Path(tmp) / "runtime.json"
                    _escribir_runtime(
                        "127.0.0.1",
                        adaptado.server_address[1],
                        pid=12345,
                        ruta_runtime=rt_path,
                    )
                    rt = leer_runtime_api(ruta_runtime=rt_path)
                    self.assertIsNotNone(rt)
                    self.assertEqual(rt["port"], adaptado.server_address[1])

                    info = obtener_url_api_activa(ruta_runtime=rt_path)
                    self.assertTrue(info["ok"])
                    self.assertEqual(info["fuente"], "runtime")
                    self.assertEqual(info["url"], f"http://127.0.0.1:{adaptado.server_address[1]}")

                    # No borra el archivo si pertenece a otro PID
                    self.assertFalse(_limpiar_runtime(ruta_runtime=rt_path, pid=99999))
                    self.assertTrue(rt_path.is_file())
                    # Si borra si coincide el PID
                    self.assertTrue(_limpiar_runtime(ruta_runtime=rt_path, pid=12345))
                    self.assertFalse(rt_path.is_file())
            finally:
                adaptado.server_close()
        finally:
            ocupante.server_close()

    def test_estadisticas_sqlite_ahorro_real_cache_y_privacidad(self) -> None:
        from guarda_tokens.cli import main as cli_main
        from guarda_tokens.estadisticas import (
            registrar_evento_ahorro,
            reiniciar_estadisticas,
            resumen_estadisticas,
        )
        from unittest.mock import patch
        import io
        import contextlib
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats_db = root / "stats.db"
            # Archivo suficientemente grande para ahorrar tokens reales al leer rango/simbolos
            contenido = "\n".join(
                [f"def fn_{i}(x: int) -> int:\n    return x + {i}" for i in range(60)]
            )
            src = root / "grande.py"
            src.write_text(contenido, encoding="utf-8")

            env = {"GT_STATS_DB": str(stats_db), "GT_STATS_ENABLED": "1"}
            with patch.dict(os.environ, env, clear=False):
                motor = MotorArbolHibrido()
                # 1. Lectura de rango corto -> ahorro real frente al archivo completo
                r1 = motor.ejecutar("fs.read", {"path": str(src), "start": 1, "end": 4}, origen="motor")
                self.assertTrue(r1["ok"])
                self.assertFalse(r1["sin_cambios"])

                # 2. Relectura con ETag -> cache hit y ahorro real
                r2 = motor.ejecutar(
                    "fs.read",
                    {"path": str(src), "start": 1, "end": 4, "etag": r1["etag"]},
                    origen="motor",
                )
                self.assertTrue(r2["ok"])
                self.assertTrue(r2["sin_cambios"])

                # 3. CLI `gt symbols` -> registra en la misma BD
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main(["symbols", str(src)])
                self.assertEqual(rc, 0)

                # 4. Evento sin baseline objetivo -> tipo solo_salida (no infla ahorro)
                self.assertTrue(
                    registrar_evento_ahorro(
                        "code.search",
                        origen="cli",
                        bytes_salida=120,
                        tipo_medicion="solo_salida",
                    )
                )

                # 5. Comprobar resumen estadistico completo
                res = resumen_estadisticas(stats_db, limite_recientes=10)
                self.assertTrue(res["ok"])
                self.assertTrue(res["db_existe"])
                rsum = res["resumen"]
                self.assertEqual(rsum["llamadas"], 4)
                self.assertEqual(rsum["cache_hits"], 1)
                self.assertEqual(rsum["llamadas_medidas"], 3)
                self.assertGreater(rsum["tokens_ahorrados"], 0)
                self.assertGreater(rsum["pct_ahorro_medido"], 0.0)
                self.assertEqual(len(res["recientes"]), 4)
                self.assertIn("fs.read", [o["operacion"] for o in res["por_operacion"]])
                self.assertIn("code.symbols", [o["operacion"] for o in res["por_operacion"]])

                # 6. Filtro por operacion
                solo_read = resumen_estadisticas(stats_db, operacion="fs.read")
                self.assertEqual(solo_read["resumen"]["llamadas"], 2)

                # 7. Privacidad: la BD no contiene el contenido literal del archivo
                crudo_db = stats_db.read_bytes()
                self.assertNotIn(b"return x + 59", crudo_db)

                # 8. CLI `gt stats` y `--reset`
                buf_stats = io.StringIO()
                with contextlib.redirect_stdout(buf_stats):
                    rc_s = cli_main(["--compact", "stats", "--db-path", str(stats_db), "--recent", "2"])
                self.assertEqual(rc_s, 0)
                parsed = json.loads(buf_stats.getvalue())
                self.assertTrue(parsed["ok"])
                self.assertEqual(parsed["resumen"]["llamadas"], 4)
                self.assertEqual(len(parsed["recientes"]), 2)

                rst = reiniciar_estadisticas(stats_db)
                self.assertTrue(rst["ok"])
                self.assertEqual(rst["eliminados"], 4)
                vacio = resumen_estadisticas(stats_db)
                self.assertEqual(vacio["resumen"]["llamadas"], 0)

    def test_puntero_project_root_y_rutas_usuario(self) -> None:
        from unittest.mock import patch
        from guarda_tokens.actualizador import detectar_raiz_proyecto
        from guarda_tokens.configuracion import (
            guardar_config_usuario,
            leer_config_usuario,
            obtener_project_root,
        )
        from guarda_tokens.estadisticas import resolver_ruta_db_estadisticas

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_dir = root / "cfg"
            data_dir = root / "data"
            fake_repo = root / "mi_repo"
            fake_repo.mkdir()

            with patch.dict(
                os.environ,
                {
                    "GT_CONFIG_DIR": str(cfg_dir),
                    "GT_USER_DATA_DIR": str(data_dir),
                    "GT_PROJECT_ROOT": "",
                    "GT_STATS_DB": "",
                },
                clear=False,
            ):
                # Persistir puntero en config.json de usuario
                self.assertTrue(guardar_config_usuario({"project_root": str(fake_repo)}))
                self.assertEqual(leer_config_usuario()["project_root"], str(fake_repo))
                self.assertEqual(obtener_project_root(), fake_repo)
                self.assertEqual(detectar_raiz_proyecto(), fake_repo)

                # GT_PROJECT_ROOT tiene prioridad sobre config.json
                override = root / "override_repo"
                with patch.dict(os.environ, {"GT_PROJECT_ROOT": str(override)}, clear=False):
                    self.assertEqual(detectar_raiz_proyecto(), override)

                # Separacion de datos de usuario
                self.assertEqual(
                    resolver_ruta_db_estadisticas(),
                    data_dir / "estadisticas_ahorro.db",
                )

    def test_ciclo_vida_global_setup_update_doctor_uninstall(self) -> None:
        from unittest.mock import patch
        from guarda_tokens.actualizador import (
            ejecutar_actualizacion,
            ejecutar_desinstalacion,
            ejecutar_setup,
        )
        from guarda_tokens.configuracion import leer_config_usuario
        from guarda_tokens.ecosistema import diagnosticar_ecosistema

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "Guarda-Tokens"
            (repo / ".git").mkdir(parents=True)
            (repo / "src" / "guarda_tokens").mkdir(parents=True)
            (repo / "recursos" / "integraciones" / "antigravity").mkdir(parents=True)
            (repo / "pyproject.toml").write_text('[project]\nname = "guarda-tokens"\nversion = "1.2.3"\n', encoding="utf-8")
            (repo / "src" / "guarda_tokens" / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
            (repo / "recursos" / "integraciones" / "antigravity" / "AGENTS_RULE.md").write_text(
                "# Regla `gt`\n", encoding="utf-8"
            )

            home = root / "home"
            (home / ".gemini").mkdir(parents=True)
            cfg_dir = root / "cfg"
            data_dir = root / "data"
            data_dir.mkdir(parents=True)
            stats_file = data_dir / "estadisticas_ahorro.db"
            stats_file.write_bytes(b"sqlite-placeholder")

            comandos_ejecutados: list[list[str]] = []

            def fake_run_cmd(args: list[str], **_kwargs: object) -> tuple[int, str, str]:
                comandos_ejecutados.append(list(args))
                if args and "git" in args[0]:
                    return 0, "Already up to date.", ""
                return 0, "ok", ""

            with patch.dict(
                os.environ,
                {
                    "GT_CONFIG_DIR": str(cfg_dir),
                    "GT_USER_DATA_DIR": str(data_dir),
                    "GT_PROJECT_ROOT": "",
                    "GT_STATS_DB": "",
                    "GT_NO_AUTO_INTEGRATIONS": "1",
                },
                clear=False,
            ), patch("guarda_tokens.actualizador._run_cmd", side_effect=fake_run_cmd):
                # 1. SETUP: guarda puntero, instala wheel no-editable y sincroniza integracion
                r_setup = ejecutar_setup(project_root=repo, home=home)
                self.assertTrue(r_setup["ok"])
                self.assertTrue(r_setup["puntero_guardado"])
                self.assertEqual(leer_config_usuario()["project_root"], str(repo.resolve()))
                self.assertTrue(r_setup["paquete_global"]["reinstalado"])
                self.assertEqual(r_setup["paquete_global"]["modo"], "no-editable")
                self.assertTrue(
                    any("pip" in c and "install" in c and "." in c and "-e" not in c for c in comandos_ejecutados)
                )
                plugin_dir = home / ".gemini" / "config" / "plugins" / "guarda-tokens"
                self.assertTrue(plugin_dir.is_dir())

                # 2. UPDATE: hace git pull y reinstala wheel no-editable
                comandos_ejecutados.clear()
                r_upd = ejecutar_actualizacion(
                    project_root=repo,
                    check_only=False,
                    pull=True,
                    reinstall_package=True,
                    home=home,
                )
                self.assertTrue(r_upd["ok"])
                self.assertTrue(r_upd["paquete_global"]["reinstalado"])
                self.assertTrue(any("git" in c[0] for c in comandos_ejecutados))
                self.assertTrue(
                    any("pip" in c and "install" in c and "." in c and "-e" not in c for c in comandos_ejecutados)
                )

                # 2b. UPDATE --no-reinstall: omite pip
                comandos_ejecutados.clear()
                r_upd_no = ejecutar_actualizacion(
                    project_root=repo,
                    check_only=False,
                    pull=True,
                    reinstall_package=False,
                    home=home,
                )
                self.assertTrue(r_upd_no["ok"])
                self.assertTrue(r_upd_no["paquete_global"].get("skipped"))
                self.assertFalse(any("pip" in c for c in comandos_ejecutados))

                # 3. DOCTOR: reporta instalacion, project_root y estadisticas_db
                doc = diagnosticar_ecosistema()
                self.assertIn("instalacion", doc)
                self.assertEqual(doc["instalacion"]["project_root"], str(repo.resolve()))
                self.assertTrue(doc["instalacion"]["project_root_valido"])
                self.assertTrue(doc["rutas"]["estadisticas_db_existe"])

                # 4a. UNINSTALL --dry-run: no borra nada
                comandos_ejecutados.clear()
                r_dry = ejecutar_desinstalacion(dry_run=True, purge=True, home=home)
                self.assertTrue(r_dry["ok"])
                self.assertTrue(plugin_dir.is_dir())
                self.assertTrue(stats_file.is_file())
                self.assertFalse(comandos_ejecutados)

                # 4b. UNINSTALL sin --purge: borra plugin/config y desinstala pip, preserva datos
                r_un = ejecutar_desinstalacion(dry_run=False, purge=False, home=home)
                self.assertTrue(r_un["ok"])
                self.assertFalse(plugin_dir.exists())
                self.assertTrue(r_un["config_eliminado"])
                self.assertFalse(r_un["datos_eliminados"])
                self.assertTrue(stats_file.is_file())
                self.assertTrue(any("uninstall" in c for c in comandos_ejecutados))

                # 4c. UNINSTALL --purge: borra tambien la carpeta de datos
                r_purge = ejecutar_desinstalacion(dry_run=False, purge=True, remove_package=False, home=home)
                self.assertTrue(r_purge["ok"])
                self.assertTrue(r_purge["datos_eliminados"])
                self.assertFalse(data_dir.exists())

    def test_auto_update_ttl_24h(self) -> None:
        from datetime import datetime, timedelta, timezone
        from unittest.mock import patch
        from guarda_tokens.actualizador import auto_actualizar_si_corresponde
        from guarda_tokens.configuracion import guardar_config_usuario, leer_config_usuario

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "Guarda-Tokens"
            (repo / ".git").mkdir(parents=True)
            (repo / "src" / "guarda_tokens").mkdir(parents=True)
            (repo / "pyproject.toml").write_text('[project]\nname = "guarda-tokens"\nversion = "1.2.3"\n', encoding="utf-8")
            (repo / "src" / "guarda_tokens" / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
            cfg_dir = root / "cfg"
            home = root / "home"
            calls: list[list[str]] = []
            behind = ["0"]

            def fake_run_cmd(args: list[str], **_kwargs: object) -> tuple[int, str, str]:
                calls.append(list(args))
                if args[:2] == ["git", "rev-list"]:
                    return 0, behind[0], ""
                if args[:2] == ["git", "pull"]:
                    return 0, "Already up to date.", ""
                return 0, "ok", ""

            base_env = {
                "GT_CONFIG_DIR": str(cfg_dir),
                "GT_PROJECT_ROOT": str(repo),
                "GT_NO_AUTO_UPDATE": "0",
                "GT_NO_AUTO_INTEGRATIONS": "1",
            }
            with patch.dict(os.environ, base_env, clear=False), patch(
                "guarda_tokens.actualizador._run_cmd", side_effect=fake_run_cmd
            ):
                # 1. Sin timestamp previo -> comprueba y guarda ultimo_auto_update
                r1 = auto_actualizar_si_corresponde(project_root=repo, home=home)
                self.assertTrue(r1["ok"])
                self.assertEqual(r1["accion"], "al_dia")
                self.assertIn("ultimo_auto_update", leer_config_usuario())
                self.assertTrue(calls)

                # 2. Llamada inmediata -> omitida por TTL de 24h (sin red)
                calls.clear()
                r2 = auto_actualizar_si_corresponde(project_root=repo, home=home)
                self.assertEqual(r2["accion"], "omitido_ttl")
                self.assertFalse(calls)

                # 3. Timestamp antiguo (>24h) + 2 commits pendientes -> pull + reinstalacion no-editable
                viejo = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
                guardar_config_usuario({"ultimo_auto_update": viejo})
                behind[0] = "2"
                r3 = auto_actualizar_si_corresponde(project_root=repo, home=home)
                self.assertTrue(r3["ok"])
                self.assertEqual(r3["accion"], "actualizado")
                self.assertTrue(any(c[:2] == ["git", "pull"] for c in calls))
                self.assertTrue(any("pip" in c and "install" in c and "-e" not in c for c in calls))

                # 4. Opt-out via GT_NO_AUTO_UPDATE=1
                calls.clear()
                with patch.dict(os.environ, {"GT_NO_AUTO_UPDATE": "1"}, clear=False):
                    r4 = auto_actualizar_si_corresponde(project_root=repo, home=home)
                    self.assertEqual(r4["accion"], "desactivado")
                    self.assertFalse(calls)

    def test_paralelismo_jobs_sync_y_async_en_estadisticas(self) -> None:
        import time
        from unittest.mock import patch
        from guarda_tokens.estadisticas import (
            reiniciar_estadisticas,
            resumen_estadisticas,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats_db = root / "stats.db"
            with patch.dict(
                os.environ,
                {"GT_STATS_DB": str(stats_db), "GT_STATS_ENABLED": "1"},
                clear=False,
            ):
                gestor = GestorJobs(dir_jobs=root / "jobs")

                # 1. Job rapido (sync): tiempo_paralelo_ms == 0
                r_sync = gestor.ejecutar_o_encolar(
                    lambda: {"ok": True, "resumen": "rapido"},
                    nodo="deps.check",
                    sync_wait_ms=1000,
                    timeout_s=5,
                )
                self.assertEqual(r_sync["http_status"], 200)

                # 2. Job lento (async_202): espera ~30ms y corre ~180ms -> paralelo > 0
                avisos = []
                r_async = gestor.ejecutar_o_encolar(
                    lambda: (time.sleep(0.18) or {"ok": True, "resumen": "bg_ok"}),
                    nodo="audit.report",
                    sync_wait_ms=30,
                    timeout_s=5,
                    on_finish=avisos.append,
                )
                self.assertEqual(r_async["http_status"], 202)
                for _ in range(50):
                    if avisos:
                        break
                    time.sleep(0.02)
                self.assertTrue(avisos)

                res = resumen_estadisticas(stats_db)
                par = res["paralelismo"]
                self.assertEqual(par["jobs_total"], 2)
                self.assertEqual(par["jobs_sync"], 1)
                self.assertEqual(par["jobs_async"], 1)
                self.assertGreater(par["tiempo_paralelo_ms"], 0)
                self.assertGreaterEqual(par["tiempo_total_bg_ms"], par["tiempo_paralelo_ms"])

                rst = reiniciar_estadisticas(stats_db)
                self.assertEqual(rst["eliminados_paralelismo"], 2)
                self.assertEqual(resumen_estadisticas(stats_db)["paralelismo"]["jobs_total"], 0)

    def test_sellos_paralelismo_coste_cero(self) -> None:
        from guarda_tokens.estadisticas import (
            confirmar_sello_paralelismo,
            registrar_evento_paralelismo,
            resumen_estadisticas,
        )

        with tempfile.TemporaryDirectory() as tmp:
            stats_db = Path(tmp) / "stats.db"
            # Job async de 60s con retorno 202 en 50ms
            ok = registrar_evento_paralelismo(
                "j-test60",
                "test.verify",
                modo="async_202",
                estado="ok",
                duracion_ms=60000,
                sync_wait_ms=50,
                inicio_utc="2026-12-25T10:00:00.000+00:00",
                retorno_202_utc="2026-12-25T10:00:00.050+00:00",
                fin_bg_utc="2026-12-25T10:01:00.050+00:00",
                ruta_db=stats_db,
            )
            self.assertTrue(ok)

            # Sin sello del host: tiempo_bg_desacoplado_ms == 59950, confirmado == 0
            r0 = resumen_estadisticas(stats_db)["paralelismo"]
            self.assertEqual(r0["tiempo_bg_desacoplado_ms"], 59950)
            self.assertEqual(r0["jobs_confirmados"], 0)
            self.assertEqual(r0["tiempo_paralelo_confirmado_ms"], 0)

            # Con sello del host a los 20s -> confirmado exacto = 40050ms
            conf = confirmar_sello_paralelismo(
                "j-test60",
                "2026-12-25T10:00:20.000+00:00",
                fuente="hook_host",
                ruta_db=stats_db,
            )
            self.assertTrue(conf["ok"])
            self.assertEqual(conf["tiempo_paralelo_confirmado_ms"], 40050)

            r1 = resumen_estadisticas(stats_db)["paralelismo"]
            self.assertEqual(r1["jobs_confirmados"], 1)
            self.assertEqual(r1["tiempo_paralelo_confirmado_ms"], 40050)

            # Si el sello llega despues de fin_bg_utc -> confirmado = 0 (nunca infla)
            conf_tarde = confirmar_sello_paralelismo(
                "j-test60",
                "2026-12-25T10:02:00.000+00:00",
                fuente="audit_mensaje_usuario",
                ruta_db=stats_db,
            )
            self.assertTrue(conf_tarde["ok"])
            self.assertEqual(conf_tarde["tiempo_paralelo_confirmado_ms"], 0)

    def test_fs_read_por_simbolo_y_cli_compacto_por_defecto(self) -> None:
        import contextlib
        import io
        from guarda_tokens.cli import main as cli_main

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "ejemplo.py"
            src.write_text(
                "def primera():\n    return 1\n\ndef objetivo(x: int) -> int:\n    return x * 2\n",
                encoding="utf-8",
            )
            motor = MotorArbolHibrido()
            r_ok = motor.ejecutar("fs.read", {"path": str(src), "symbol": "objetivo"}, registrar_stats=False)
            self.assertTrue(r_ok["ok"])
            self.assertEqual(r_ok["simbolo"], "objetivo")
            self.assertEqual(r_ok["rango"], [4, 5])
            self.assertIn("return x * 2", r_ok["contenido"])

            # Simbolo inexistente -> error accionable con disponibles
            r_miss = motor.ejecutar("fs.read", {"path": str(src), "symbol": "no_existe"}, registrar_stats=False)
            self.assertFalse(r_miss["ok"])
            self.assertIn("objetivo", r_miss["disponibles"])

            # CLI por defecto emite 1 sola linea compacta; --pretty indenta
            buf_def = io.StringIO()
            with contextlib.redirect_stdout(buf_def):
                rc = cli_main(["read", str(src), "--symbol", "objetivo"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(buf_def.getvalue().strip().splitlines()), 1)

            buf_pretty = io.StringIO()
            with contextlib.redirect_stdout(buf_pretty):
                rc_p = cli_main(["--pretty", "read", str(src), "--symbol", "objetivo"])
            self.assertEqual(rc_p, 0)
            self.assertGreater(len(buf_pretty.getvalue().strip().splitlines()), 1)

    def test_cache_etag_persistente_y_cruce_offline_audit(self) -> None:
        from guarda_tokens.estadisticas import (
            cruzar_turnos_con_paralelismo,
            registrar_evento_paralelismo,
            resumen_estadisticas,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats_db = root / "stats.db"
            src = root / "mod.py"
            src.write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {"GT_STATS_DB": str(stats_db), "GT_STATS_ENABLED": "1"},
                clear=False,
            ):
                # 1. Primera instancia de MotorArbolHibrido lee y guarda ETag persistente
                r1 = MotorArbolHibrido().ejecutar("fs.read", {"path": str(src), "start": 1, "end": 3})
                self.assertTrue(r1["ok"])
                self.assertFalse(r1["sin_cambios"])

                # 2. Segunda instancia NUEVA (simula nueva llamada CLI) sin pasar --etag -> hit!
                r2 = MotorArbolHibrido().ejecutar("fs.read", {"path": str(src), "start": 1, "end": 3})
                self.assertTrue(r2["ok"])
                self.assertTrue(r2["sin_cambios"])

                # 3. fresh=True fuerza lectura completa aunque no haya cambiado
                r3 = MotorArbolHibrido().ejecutar(
                    "fs.read", {"path": str(src), "start": 1, "end": 3, "fresh": True}
                )
                self.assertTrue(r3["ok"])
                self.assertFalse(r3["sin_cambios"])
                self.assertIn("b = 2", r3["contenido"])

                # 4. Cruce offline gt audit -> confirma tiempo_paralelo_confirmado_ms (0 tokens)
                registrar_evento_paralelismo(
                    "j-audit1",
                    "test.verify",
                    modo="async_202",
                    estado="ok",
                    duracion_ms=20000,
                    sync_wait_ms=50,
                    inicio_utc="2026-12-25T10:00:00+00:00",
                    retorno_202_utc="2026-12-25T10:00:00.050+00:00",
                    fin_bg_utc="2026-12-25T10:00:20.050+00:00",
                    ruta_db=stats_db,
                )
                n_conf = cruzar_turnos_con_paralelismo(
                    [
                        "2026-12-25T09:59:00+00:00",  # antes del job (ignorar)
                        "2026-12-25T10:00:05.050+00:00",  # durante el job -> 15000ms!
                        "2026-12-25T10:00:12.000+00:00",  # segundo mensaje (toma el primero)
                    ],
                    ruta_db=stats_db,
                )
                self.assertEqual(n_conf, 1)
                par = resumen_estadisticas(stats_db)["paralelismo"]
                self.assertEqual(par["jobs_confirmados"], 1)
                self.assertEqual(par["tiempo_paralelo_confirmado_ms"], 15000)

    def test_search_agrupado_symbols_etag_y_baseline_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats_db = root / "stats.db"
            f = root / "largo.py"
            f.write_text(
                "def alpha():\n    # marcador " + ("x" * 200) + "\n    return 1\n"
                "def beta():\n    # marcador dos\n    return 2\n",
                encoding="utf-8",
            )
            # 1. buscar_json agrupado + baseline real
            m_search: dict[str, object] = {}
            res_grp = buscar_json(root, "marcador", agrupado=True, metricas=m_search)
            self.assertTrue(res_grp["ok"])
            self.assertEqual(res_grp["total"], 2)
            self.assertIn("largo.py", res_grp["por_archivo"])
            self.assertEqual(len(res_grp["por_archivo"]["largo.py"]), 2)
            self.assertEqual(m_search["tipo_medicion"], "real")
            self.assertGreater(int(m_search["bytes_baseline"]), 200)

            # 2. listar_arbol_compacto con baseline real
            m_tree: dict[str, object] = {}
            tr = listar_arbol_compacto(root, metricas=m_tree)
            self.assertTrue(tr["ok"])
            self.assertEqual(m_tree["tipo_medicion"], "real")
            self.assertGreater(int(m_tree["bytes_baseline"]), 0)

            # 3. Cache ETag persistente para code.symbols
            with patch.dict(
                os.environ,
                {"GT_STATS_DB": str(stats_db), "GT_STATS_ENABLED": "1"},
                clear=False,
            ):
                s1 = MotorArbolHibrido().ejecutar("code.symbols", {"path": str(f)})
                self.assertTrue(s1["ok"])
                self.assertFalse(s1["sin_cambios"])
                self.assertTrue(s1.get("etag"))

                s2 = MotorArbolHibrido().ejecutar("code.symbols", {"path": str(f)})
                self.assertTrue(s2["ok"])
                self.assertTrue(s2["sin_cambios"])

                s3 = MotorArbolHibrido().ejecutar("code.symbols", {"path": str(f), "fresh": True})
                self.assertTrue(s3["ok"])
                self.assertFalse(s3["sin_cambios"])
                self.assertEqual(s3["total"], 2)

    def test_fs_read_diff_en_memoria_y_read_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            grande = root / "grande.py"
            lineas_orig = [f"v_{i} = {i}" for i in range(40)]
            grande.write_text("\n".join(lineas_orig) + "\n", encoding="utf-8")

            otro = root / "otro.py"
            otro.write_text("def hola():\n    return 'ok'\n", encoding="utf-8")

            motor = MotorArbolHibrido()
            # 1. Primera lectura llena cache en memoria
            r1 = motor.ejecutar("fs.read", {"path": str(grande), "start": 1, "end": 40})
            self.assertTrue(r1["ok"])
            self.assertFalse(r1.get("es_diff", False))

            # 2. Cambiar 1 linea de 40 -> devuelve diff compacto mas pequeno que el rango
            lineas_mod = list(lineas_orig)
            lineas_mod[20] = "v_20 = 99999"
            grande.write_text("\n".join(lineas_mod) + "\n", encoding="utf-8")
            r2 = motor.ejecutar("fs.read", {"path": str(grande), "start": 1, "end": 40})
            self.assertTrue(r2["ok"])
            self.assertTrue(r2.get("es_diff"))
            self.assertIn("+v_20 = 99999", r2["diff"])
            self.assertNotIn("contenido", r2)

            # 3. fs.read_batch lee rango + simbolo en 1 sola llamada
            rb = motor.ejecutar(
                "fs.read_batch",
                {"items": [f"{grande}:1-3", f"{otro}#hola"], "fresh": True},
            )
            self.assertTrue(rb["ok"])
            self.assertEqual(rb["total"], 2)
            self.assertEqual(rb["items"][0]["rango"], [1, 3])
            self.assertEqual(rb["items"][1]["simbolo"], "hola")
            self.assertIn("return 'ok'", rb["items"][1]["contenido"])


if __name__ == "__main__":
    unittest.main()
