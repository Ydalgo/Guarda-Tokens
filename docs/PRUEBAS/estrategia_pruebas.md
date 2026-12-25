# Estrategia de Pruebas — Guarda Tokens

## Objetivo
Verificar de forma determinista y sin dependencias externas el correcto funcionamiento de las utilidades de ahorro de tokens, el auditor SQLite (incluyendo `--privacy-strict`), el registro de adaptadores, el almacen crudo idempotente, el registro canonico de dependencias y la API HTTP local.

## Comando canonico
```powershell
$env:PYTHONPATH="src"
$env:NO_PROXY="127.0.0.1,localhost"
$env:no_proxy="127.0.0.1,localhost"
python -m unittest discover -s tests -p "test_*.py" -v
```

*(Nota: `NO_PROXY=127.0.0.1,localhost` evita que un proxy local en entornos restringidos intercepte `test_api_health`.)*

## Cobertura actual (`tests/test_guarda_tokens.py` + `tests/test_integracion_e2e.py`)
1. `test_mapa_simbolos_python_y_js` — Extraccion AST/regex de simbolos y rangos de lineas.
2. `test_buscar_json_y_resumen_log` — Busqueda acotada y conteo de errores/avisos en logs.
3. `test_verificar_rapido_y_clasificacion` — `py_compile` silencioso y clasificacion fina de comandos.
4. `test_auditor_sqlite_y_sql_compacto` — Indexacion de transcripts y bloqueo de SQL no-`SELECT`.
5. `test_auditor_privacy_strict_y_hashes_locales` — Ausencia de `prompt_texto`, `resumen`, `comando_o_ruta` y nombres de archivo en modo estricto.
6. `test_interfaz_adaptadores_multi_agente` — Estado del registro (`antigravity` y `opencode` reales; `claude_code` preparado).
7. `test_almacen_crudo_multiformato_e_idempotente` — Ingesta `.jsonl`, `.json`, `.log` y `.db` con captura DDL e idempotencia.
8. `test_configuracion_y_registro_dependencias` — Cero dependencias obligatorias, utilidades puras y declaracion de `gtm`/`node`.
9. `test_json_reparador_y_esquema` — Reparacion determinista de JSON y validacion de esquema.
10. `test_arbol_motor_etag_tree_y_telemetria` — `fs.read` con cache ETag, `fs.tree`, `git.gtm`, telemetria por nodo y reparacion automatica en entrada.
11. `test_jobs_sync_202_bandeja_y_timeout` — Respuesta `200`, contrato `202 FINALIZAR_TURNO`, correlacion por `job_id`, bandeja coalesced y timeout duro.
12. `test_adaptador_opencode_real_y_exclusion_sensibles` — `AdaptadorOpenCode` con `privacy_strict=True` y exclusion de tabla `credential` en almacen crudo.
13. `test_informe_ahorro_estimado_por_nodo` — Calculo de `relecturas_evitables`, `pct_relecturas`, `polling_evitable` y desglose `por_nodo` en `gt report`.
14. `test_api_health` — Respuesta `/api/health` del servidor `ThreadingHTTPServer`.
15. `test_cli_comandos_principales` (E2E) — Ejecucion real de `gt deps`, `tree`, `read` (ETag), `format-json` y `node`.
16. `test_api_http_nodos_etag_json_reparado_y_jobs` (E2E) — Flujo HTTP real sobre `/api/nodes`, `/api/node`, `/api/telemetry`, `/api/format-json`, `/api/job` y `/api/jobs/inbox`.
17. `test_cli_read_utf8_con_emoji_en_cp1252` (E2E) — Verifica `gt read` con emojis (`✅`, `🚀`) bajo `PYTHONUTF8=0` y `PYTHONIOENCODING=cp1252`.
18. `test_ecosistema_contrato_unificado_y_doctor` — Verifica envelope `gt/v1`, `obtener_version_info()`, `diagnosticar_ecosistema()`, `norma.run` y `eco.doctor`.
19. `test_actualizador_integraciones_y_pilares_faltantes` — Verifica sincronizacion no destructiva e idempotente de reglas de agente, deteccion e instalacion simulada de pilares faltantes (`git clone` + `pip install -e`) y `ejecutar_actualizacion` en modo `check`.

## Ultimo resultado verificado (2026-12-25)
- `py_compile` / `compileall` en `src/guarda_tokens/`: **OK**.
- Suite `unittest` (unitarias + E2E): **19/19 pruebas OK** en `8.852s`.
