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


if __name__ == "__main__":
    unittest.main()
