# Historial de Cambios (CHANGELOG) — Guarda Tokens

## [Sin publicar]

### Instaladores de 1 clic (`instalar.ps1`, `instalar.sh`) y `README.md` al dia
- Creados [`instalar.ps1`](../../instalar.ps1) (Windows) e [`instalar.sh`](../../instalar.sh) (Linux/macOS) para comprobar Python 3.10+, instalar `gt` global **no-editable** (con reintento automatico si falta `setuptools`), ejecutar `gt setup` y `gt doctor`.
- Actualizado [`README.md`](../../README.md) con la instalacion en 1 paso, el ciclo de vida de 4 comandos (`setup`, `update` TTL 24 h, `doctor`, `uninstall`), los comandos actuales (`read --symbol`, `read-batch`, `search --group`, `stats`), la separacion codigo/datos y los endpoints vigentes.

### Diff en memoria para `fs.read` y lectura en lote (`gt read-batch`)
- [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py): `MotorArbolHibrido._nodo_fs_read()` conserva el ultimo rango en RAM (`_cache_contenido`, nunca en SQLite por privacidad) y devuelve `es_diff: true` con `diff` compacto cuando el archivo cambio y el diff es mas pequeno que el rango completo.
- Anadido nodo `fs.read_batch` y comando `gt read-batch` en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) para leer multiples `ruta`, `ruta:L1-L2` o `ruta#simbolo` en 1 sola llamada.
- Anadida prueba `test_fs_read_diff_en_memoria_y_read_batch` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

### `gt search --group`, cache ETag en `gt symbols` y baseline real en `search`/`tree`
- [`src/guarda_tokens/herramientas_ahorro.py`](../../src/guarda_tokens/herramientas_ahorro.py): `buscar_json()` admite `agrupado=True` (`--group` en `gt search`, `group: true` en `code.search`) para agrupar coincidencias por archivo (`por_archivo: {"ruta": [[linea, texto], ...]}`) y `metricas` para medir baseline real de lineas completas.
- [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) y [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py): `code.symbols` (`gt symbols --etag --fresh`) reutiliza `cache_etag_lecturas`, y `listar_arbol_compacto()` (`gt tree`) reporta `bytes_baseline` real via `metricas`.
- Anadida prueba `test_search_agrupado_symbols_etag_y_baseline_tree` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

### Cache ETag persistente en CLI y cruce offline `gt audit` -> paralelismo
- Anadida tabla `cache_etag_lecturas` (`clave_hash` SHA-256 -> `etag`, sin rutas ni contenidos) y helpers `leer_etag_cache()` / `guardar_etag_cache()` en [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py).
- Conectada en [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`fs.read`) con opcion `--fresh` en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) para obtener `sin_cambios: true` entre llamadas CLI incluso sin pasar `--etag`.
- Anadido `cruzar_turnos_con_paralelismo()` en [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py) y conectado al final de `indexar_transcripts()` en [`src/guarda_tokens/auditor.py`](../../src/guarda_tokens/auditor.py) para confirmar `tiempo_paralelo_confirmado_ms` (coste 0 tokens) cuando hubo un mensaje de usuario durante un job `async_202`.
- Anadida prueba `test_cache_etag_persistente_y_cruce_offline_audit` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

### JSON compacto por defecto, `gt read --symbol` y aislamiento de tests
- CLI [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py): salida JSON compacta en 1 linea **por defecto** (se anade `--pretty` para lectura humana; `--compact` se mantiene por compatibilidad), ahorrando ~25-35 % de tokens de formato en cada llamada.
- [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`fs.read`) y `gt read --symbol <nombre>`: leen una funcion/clase concreta en 1 sola llamada (evitando el doble turno `gt symbols` -> `gt read`).
- Aislado `GT_STATS_ENABLED=0` en `tests/test_guarda_tokens.py` y `tests/test_integracion_e2e.py` para no contaminar la BD real de estadisticas.
- Aclarado en `CONTRIBUTING.md` que no se exige CLA (solo DCO), evitando el falso positivo `cla: true` en `gtm status` / `gtm ship`.

### Regla instalada de Antigravity alineada con `gtm` y limpieza de restos pip
- Alineada [`recursos/integraciones/antigravity/AGENTS_RULE.md`](../../recursos/integraciones/antigravity/AGENTS_RULE.md) con el formato compacto de `gtm` (`<!-- gt-version: 1.2.3 -->`, 3 puntos: uso clave + cero polling, herramientas opcionales, fallback en 1 linea), incluyendo `gt stats`.
- Eliminadas carpetas huerfanas `~uarda_tokens` y `~uarda_tokens-1.2.3.dist-info` en `site-packages` tras un intento de reinstalacion con `gt.exe` bloqueado; confirmado `gt` instalado global **no-editable**.

### Medicion de tiempo en paralelo (`eventos_paralelismo`) en `gt stats`
- Anadida tabla `eventos_paralelismo` y funcion `registrar_evento_paralelismo()` en [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py) (en la misma BD `estadisticas_ahorro.db`, sin romper esquemas previos).
- Conectado en [`src/guarda_tokens/jobs.py`](../../src/guarda_tokens/jobs.py) para registrar cada job `sync` y `async_202`, midiendo `duracion_ms`, `espera_agente_ms` y `tiempo_paralelo_ms = max(0, duracion_ms - sync_wait_ms)`.
- Expuesto el bloque `paralelismo` en `resumen_estadisticas()` (`gt stats` y `GET /api/stats`) y limpieza conjunta en `reiniciar_estadisticas()`.
- Anadida prueba `test_paralelismo_jobs_sync_y_async_en_estadisticas` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).
- Refinado `eventos_paralelismo` con enfoque **coste 0 tokens** (sin `job-ack` en el LLM): anadidos sellos `inicio_utc`, `retorno_202_utc`, `fin_bg_utc`, `turno_liberado_utc`, `tiempo_paralelo_confirmado_ms` y `fuente_sello` (con migracion `ALTER TABLE` segura) en [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py), rellenados desde [`src/guarda_tokens/jobs.py`](../../src/guarda_tokens/jobs.py) y confirmables via hook nativo `POST /api/job/turn-released` en [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) o cruce offline.
- `gt stats` distingue ahora `tiempo_bg_desacoplado_ms` (exacto del motor) frente a `tiempo_paralelo_confirmado_ms` y `jobs_confirmados` (solo cuando hay sello real del host/`gt audit`). Probado en `test_sellos_paralelismo_coste_cero` y en `tests/test_integracion_e2e.py`.

### Instalacion global no-editable, puntero `GT_PROJECT_ROOT` y datos separados
- Anadidas utilidades de rutas de usuario (`dir_datos_usuario()`, `dir_config_usuario()`, `leer_config_usuario()`, `guardar_config_usuario()`, `obtener_project_root()`) en [`src/guarda_tokens/configuracion.py`](../../src/guarda_tokens/configuracion.py) siguiendo el mismo patron de `gtm`: codigo en `site-packages` (no-editable) y datos en `%LOCALAPPDATA%\guarda-tokens` (Windows) / `~/.local/share/guarda-tokens` (Linux/macOS), overrideables con `GT_USER_DATA_DIR`, `GT_CONFIG_DIR`, `GT_PROJECT_ROOT` y `GT_STATS_DB`.
- Actualizado [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py): `detectar_raiz_proyecto()` usa el puntero persistente (`GT_PROJECT_ROOT` -> `config.json` -> fallback) y `ejecutar_actualizacion()` persiste `project_root` y reinstala automaticamente el wheel global **no-editable** (`pip install . --no-build-isolation --no-deps`) tras actualizar.
- Optimizado [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py) con `timeout=0.5` para fallo rapido en sandboxes sin escritura y fallback de lectura `?mode=ro&immutable=1` cuando SQLite WAL no puede abrir `-shm`.
- Anadida prueba `test_puntero_project_root_y_rutas_usuario` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

### Ciclo de vida unificado de 4 operaciones (`gt setup`, `gt update`, `gt doctor`, `gt uninstall`)
- Anadidas `ejecutar_setup()` y `ejecutar_desinstalacion()` en [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py) y expuestas en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) como `gt setup` (`--project-root`, `--no-install`, `--no-integrations`), `gt update` (`--no-reinstall`) y `gt uninstall` (`--purge`, `--dry-run`, `--keep-package`).
- Enriquecido `diagnosticar_ecosistema()` (`gt doctor`) en [`src/guarda_tokens/ecosistema.py`](../../src/guarda_tokens/ecosistema.py) con el bloque `instalacion` (`modo`, `paquete_ruta`, `project_root`, `project_root_valido`, `config_usuario`) y el estado de `estadisticas_db`.
- Anadida prueba integral `test_ciclo_vida_global_setup_update_doctor_uninstall` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) cubriendo `setup`, `update` (con y sin reinstalacion), `doctor` y `uninstall` (`--dry-run`, normal preservando datos, y `--purge`).
- Anadida `auto_actualizar_si_corresponde()` (TTL por defecto **24 h**, `GT_AUTO_UPDATE_TTL_S`, opt-out `GT_NO_AUTO_UPDATE=1`) en [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py), conectada en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) y probada en `test_auto_update_ttl_24h`.

### Control estadistico persistente en SQLite de tokens ahorrados (`gt stats`, `/api/stats`)
- Creado [`src/guarda_tokens/estadisticas.py`](../../src/guarda_tokens/estadisticas.py) con esquema SQLite en modo WAL (`eventos_ahorro`) en `~/.guarda-tokens/estadisticas_ahorro.db` (overrideable via `GT_STATS_DB` y desactivable con `GT_STATS_ENABLED=0`) para acumular estadisticas entre proyectos y sesiones sin contaminar repositorios ni almacenar contenido de archivos, prompts o secretos.
- Medicion objetiva y conservadora (`1 token ≈ 4 bytes UTF-8`): `tipo_medicion="real"` cuando existe baseline medido (`fs.read` con rango o cache hit ETag, `code.symbols`, `log.summary` y salida bruta de `test.verify`) y `tipo_medicion="solo_salida"` en el resto para no inflar cifras.
- Anadido parametro opcional `metricas` en `verificar_rapido()` ([`src/guarda_tokens/herramientas_ahorro.py`](../../src/guarda_tokens/herramientas_ahorro.py)) sin alterar la salida JSON compacta.
- Integrado el registro automatico en [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py), [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) (`GET /api/stats` y endpoints directos) y [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) (nuevo subcomando `gt stats` con `--db-path`, `--days`, `--op`, `--recent`, `--reset`).
- Anadida constante `RUTA_DB_ESTADISTICAS` y `ESTADISTICAS_ACTIVAS` en [`src/guarda_tokens/configuracion.py`](../../src/guarda_tokens/configuracion.py) y registrado el modulo `estadisticas` en [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py).
- Anadida prueba unitaria `test_estadisticas_sqlite_ahorro_real_cache_y_privacidad` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) y validacion de `GET /api/stats` en [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py).

### `gt verify` autodetecta `src/` en `PYTHONPATH` y admite `--pythonpath`
- Actualizado `verificar_rapido()` en [`src/guarda_tokens/herramientas_ahorro.py`](../../src/guarda_tokens/herramientas_ahorro.py) para anteponer automaticamente `src/` (desde `cwd` o el padre de `unittest_dir`) y las rutas recibidas en `pythonpath` al `PYTHONPATH` del subproceso `unittest` (preservando entradas previas sin duplicar).
- Anadida opcion `--pythonpath` en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) y reenvio de `pythonpath` en [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) (`/api/verify`) y [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`test.verify`).
- Ampliada `test_verificar_rapido_y_clasificacion` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) y actualizada la guia de uso en [`recursos/integraciones/antigravity/AGENTS_RULE.md`](../../recursos/integraciones/antigravity/AGENTS_RULE.md) (incluyendo recordatorio de entrecomillar regex con `|` en PowerShell).

### Eliminada la obligacion y descarga automatica de `gtm` y `norma`
- Eliminada la instalacion/clonacion automatica desde GitHub (`--install-missing`) en [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py), [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py), [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) y [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py).
- `gestion_pilar()` ahora solo comprueba disponibilidad de `gtm`/`norma` (y permite `--sync-ecosystem` si ya estan clonados localmente), devolviendo `accion: "ninguna"` cuando faltan.
- Actualizadas [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py), [`src/guarda_tokens/ecosistema.py`](../../src/guarda_tokens/ecosistema.py) (`gt doctor`) y todas las plantillas en [`recursos/integraciones/`](../../recursos/integraciones/README.md) para indicar que `norma` y `gtm` son **opcionales** (sin obligar a tenerlos ni descargarlos automaticamente).
- Actualizada [`docs/ECOSISTEMA_V1.md`](../ECOSISTEMA_V1.md) y ajustadas las pruebas en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

### Plantillas de integracion como fuente unica de verdad de `gt`
- Simplificadas las 4 plantillas en [`recursos/integraciones/`](../../recursos/integraciones/README.md) (`antigravity/AGENTS_RULE.md`, `opencode/AGENTS.md`, `codex/AGENTS.md`, `claude_code/CLAUDE.md`) para que `guarda-tokens` solo defina las reglas de `gt`, sin duplicar comandos ni instrucciones de `norma` o `gtm` (cada herramienta es independiente y fuente unica de verdad de sus propias reglas).

## [1.2.4] — 2026-12-25

### Adaptacion automatica de puertos en `gt serve` y descubrimiento para conectores
- Anadidas constantes `API_PORT_FALLBACK_INTENTOS` (`GT_API_PORT_FALLBACK_ATTEMPTS`, defecto `20`) y `RUTA_RUNTIME_API` (`GT_RUNTIME_FILE`, defecto `datos/runtime.json`) en [`src/guarda_tokens/configuracion.py`](../../src/guarda_tokens/configuracion.py).
- Actualizado [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py):
  - `crear_servidor_api()` reintenta automaticamente puertos consecutivos libres (y `port=0` como ultimo recurso) si el puerto solicitado esta ocupado (`fallback_puerto=True` por defecto).
  - `iniciar_servidor_api()` publica la URL/puerto activo en `datos/runtime.json` (`_escribir_runtime`) y lo limpia al cerrar solo si pertenece al mismo PID (`_limpiar_runtime`).
  - Anadidos helpers `leer_runtime_api()` y `obtener_url_api_activa()` (`GT_API_URL` -> `runtime.json` -> defecto).
- Actualizado [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) con `--no-port-fallback` y `--runtime-file` en `gt serve` y nuevo subcomando `gt api-url`.
- Actualizadas plantillas de OpenCode ([`opencode.json`](../../recursos/integraciones/opencode/opencode.json), [`AGENTS.md`](../../recursos/integraciones/opencode/AGENTS.md)) para descubrir la URL dinamica mediante `gt api-url` / `datos/runtime.json`.
- Anadidas pruebas en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) (`test_api_fallback_puerto_ocupado_y_runtime_json`) y [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py) (`gt api-url`).

## [1.2.3] — 2026-12-25

### Autoactualizacion automatica de integraciones al detectar actualizaciones
- Actualizado [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py):
  - Anadido `_leer_version_en_disco()` para leer `__version__` desde `src/guarda_tokens/__init__.py` en disco tras un `git pull` (evitando escribir una version vieja en memoria).
  - Anadido `auto_sincronizar_integraciones_si_desactualizadas()` (local, sin red, idempotente, seguro ante `PermissionError` en sandbox y desactivable con `GT_NO_AUTO_INTEGRATIONS=1`).
  - Re-sincronizacion en subproceso dentro de `ejecutar_actualizacion()` cuando `git pull` descarga cambios reales, mas campo `integraciones_actualizadas`.
- Conectado en [`src/guarda_tokens/ecosistema.py`](../../src/guarda_tokens/ecosistema.py) (`gt doctor` autoactualiza y reporta `integraciones` / `integraciones_actualizadas`) y [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) (sincronizacion silenciosa automatica al ejecutar `gt` si hay extensiones desactualizadas).
- Anadida prueba unitaria `test_auto_sincronizar_integraciones_al_detectar_actualizacion` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

## [1.2.2] — 2026-12-25

### Endurecimiento de reglas de integracion: triada obligatoria `gt` + `norma` + `gtm`
- Actualizadas todas las plantillas de [`recursos/integraciones/`](../../recursos/integraciones/README.md) (`antigravity/AGENTS_RULE.md`, `opencode/AGENTS.md`, `opencode/opencode.json`, `codex/AGENTS.md`, `claude_code/CLAUDE.md`) para:
  - Exigir de forma obligatoria los tres pilares (`gt`, `norma`, `gtm`) y **prohibir** su sustitucion por herramientas nativas equivalentes.
  - Restringir el fallback nativo **unicamente** al caso de fallo o ausencia en `PATH` de ese pilar (reportando el error en 1 linea e intentando `gt doctor` / `gt update --install-missing` si falta, sin omitir los otros dos pilares).
- Actualizados `_generar_skill_md()` y `_generar_plugin_json()` en [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py) para reflejar la triada obligatoria en `SKILL.md` y `plugin.json`.
- Anadida prueba unitaria `test_plantillas_integracion_exigen_triada_sin_libertad_de_omision` en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).

## [1.2.1] — 2026-12-25

### Integracion nativa como plugin global de Antigravity y skills (`gtm` parity)
- Actualizado [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py) para instalar **`guarda-tokens`** con el formato nativo de cada agente:
  - **Antigravity (`antigravity-plugin`):** `~/.gemini/config/plugins/guarda-tokens/` (`plugin.json`, `skills/guarda-tokens/SKILL.md` y `rules/AGENTS.md` activa en todos los proyectos).
  - **OpenCode / Codex / Claude Code (`skill-md`):** `<agente>/skills/guarda-tokens/SKILL.md`.
- Actualizada [`docs/ECOSISTEMA_V1.md`](../ECOSISTEMA_V1.md) (seccion 3.2) y [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py).
- Ejecutado `gt update --no-pull`: plugin/skills instalados y actualizados en `antigravity`, `opencode` y `codex`. **19/19 pruebas OK** en `9.026s`.

## [1.2.0] — 2026-12-25

### Autoactualizacion desde GitHub (`gt update`), instalacion de pilares faltantes e integracion automatica
- Creado [`src/guarda_tokens/actualizador.py`](../../src/guarda_tokens/actualizador.py) con:
  - Registro canonico `REPOS_ECOSISTEMA` (`gt`, `gtm`, `norma`, overrideables via `GT_REPO_*` y `GT_TOOLS_DIR`).
  - `detectar_integraciones_locales()` y `sincronizar_integraciones()` (no destructivo e idempotente sobre `antigravity`, `opencode`, `codex` y `claude_code`, tolerante a `PermissionError`).
  - `gestion_pilar()` para detectar, clonar desde GitHub e instalar en editable (`pip install -e`) pilares faltantes y comprobar/actualizar los ya clonados.
  - `ejecutar_actualizacion()` alineado con `gtm update` (`--check`, `--no-pull`, `--no-integrations`, `--install-missing`, `--sync-ecosystem`, `--tools-dir`).
- Conectado en [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) (`gt update`), [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`eco.update`), [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) (`POST /api/update`) y [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py).
- Sincronizada version `1.2.0` en [`pyproject.toml`](../../pyproject.toml) y [`src/guarda_tokens/__init__.py`](../../src/guarda_tokens/__init__.py).
- Suite ampliada en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) y [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py): **19/19 pruebas OK** en `8.852s`.

## [1.1.0] — 2026-12-25

### Contrato unificado del ecosistema (`gt/v1`), `doctor` y delegacion `norma.run`
- Creado [`src/guarda_tokens/ecosistema.py`](../../src/guarda_tokens/ecosistema.py) con `SCHEMA_ECOSISTEMA = "gt/v1"`, `envolver_salida()`, `obtener_version_info()` y `diagnosticar_ecosistema()`.
- Declarado `norma` en [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py) junto a `gtm` y `node`, y registrado el modulo interno `ecosistema`.
- Refactorizado `_delegar_gtm` en `_delegar_cli` dentro de [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) con parseo automatico `json_data` para salidas JSON, y anadidos los nodos `norma.run` y `eco.doctor`.
- Actualizado [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) con flags globales `-V`/`--version`, `--compact` y `--envelope` (opt-in, compatible hacia atras) y subcomandos `gt version` y `gt doctor`.
- Anadido endpoint `GET /api/doctor` en [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py).
- Documentada la decision en [`docs/DECISIONES/ADR-002-contrato-unificado-ecosistema.md`](../DECISIONES/ADR-002-contrato-unificado-ecosistema.md) y enlazada en [`docs/DECISIONES/README.md`](../DECISIONES/README.md).
- Sincronizada version `1.1.0` en [`pyproject.toml`](../../pyproject.toml) y [`src/guarda_tokens/__init__.py`](../../src/guarda_tokens/__init__.py).
- Suite ampliada en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) y [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py): **18/18 pruebas OK** en `8.569s`.

## [1.0.2] — 2026-12-25

### Correccion de codificacion UTF-8 en consolas Windows (`cp1252`)
- Configurado `reconfigure(encoding="utf-8", errors="replace")` en `sys.stdout` y `sys.stderr` al inicio de [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) para evitar `UnicodeEncodeError` al leer archivos con emojis (p. ej. `✅`) sin necesitar `PYTHONUTF8=1`.
- Anadida prueba E2E `test_cli_read_utf8_con_emoji_en_cp1252` en [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py): **17/17 pruebas OK** en `5.933s`.

## [1.0.1] — 2026-12-25

### Integraciones multi-agente y bateria E2E
- Creadas plantillas portables en [`recursos/integraciones/`](../../recursos/integraciones/README.md) para uso obligatorio de `gt` (y `gtm` para Git/GitHub) en **Antigravity**, **OpenCode**, **Codex** y **Claude Code / Desktop**.
- Anadida bateria de integracion end-to-end [`tests/test_integracion_e2e.py`](../../tests/test_integracion_e2e.py) probando CLI real (`deps`, `tree`, `read` con ETag, `format-json`, `node`) y API HTTP real (`/api/nodes`, `/api/node` con JSON reparado y cache ETag compartida, `/api/telemetry`, `/api/format-json`, `/api/job`, `/api/jobs/inbox`).
- Suite completa verificada: **16/16 pruebas OK** en `5.971s`.

## [1.0.0] — 2026-12-25

### Fase 4: metricas de ahorro por nodo y cierre de hoja de ruta
- Anadida estimacion conservadora de ahorro en [`src/guarda_tokens/auditor.py`](../../src/guarda_tokens/auditor.py) (`_estimar_ahorro` → campo `ahorro_estimado` en `gt report` / `GET /api/report`), cuantificando `relecturas_evitables`, `pct_relecturas`, `polling_evitable`, `chars_evitables_est`, `tokens_evitables_est` y desglose `por_nodo` (`fs.read`, `test.verify`, `code.search`, `log.summary`, `fs.tree`, `git.gtm`, `job.inbox`).
- Actualizada [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py): **14/14 pruebas OK** en `3.261s`.
- Auditoria final de portabilidad y DRY: sincronizado `version = "1.0.0"` en [`pyproject.toml`](../../pyproject.toml), eliminada la lista duplicada `IGNORAR_DIRS` en [`herramientas_ahorro.py`](../../src/guarda_tokens/herramientas_ahorro.py) (reutiliza `DIR_EXCLUIR` de `configuracion.py`), reutilizado `ahora_utc_iso()` en [`herramientas/ingestar_crudo.py`](../../herramientas/ingestar_crudo.py), y anadidos `plataforma`/`python_minimo` en `gt deps` ([`dependencias.py`](../../src/guarda_tokens/dependencias.py)).
- Completadas las Fases 0 a 4 en [`docs/ROADMAP.md`](../ROADMAP.md).

## [0.5.0] — 2026-12-25

### Fase 3: adaptador real de OpenCode y exclusion de tablas sensibles
- Implementado `AdaptadorOpenCode` real en [`src/guarda_tokens/adaptadores.py`](../../src/guarda_tokens/adaptadores.py) (`implementado = True`), leyendo `session_v2` y `session_part` en solo lectura (`abrir_sqlite_ro`), mapeando `shell`→`run_command`, `read`→`read_file`, `edit`→`edit_file`, `write`→`write_file` y asignando tokens de sesion sin duplicarlos.
- Anadido `TABLAS_SENSIBLES_DEFECTO` en [`src/guarda_tokens/configuracion.py`](../../src/guarda_tokens/configuracion.py), soporte `excluir_sensibles=True` en [`src/guarda_tokens/almacen_crudo.py`](../../src/guarda_tokens/almacen_crudo.py) y flag `--excluir-sensibles` en [`herramientas/ingestar_crudo.py`](../../herramientas/ingestar_crudo.py).
- Pruebas unitarias ampliadas en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py): **13/13 OK** en `2.885s`.

## [0.4.0] — 2026-12-25

### Fase 2: protocolo de comunicacion no bloqueante (`job.*`)
- Creado [`src/guarda_tokens/jobs.py`](../../src/guarda_tokens/jobs.py) (`GestorJobs`, `formatear_prompt_retorno`) con persistencia en `datos/jobs/<job_id>.json`, `sync_wait_ms`, `timeout_s` duro (`max_reintentos: 0`), contrato `202 Accepted` (`accion_agente: "FINALIZAR_TURNO"`, `polling_permitido: false`), correlacion por `job_id` + `etiqueta_prompt` y bandeja coalesced (`datos/jobs/bandeja/`).
- Conectado en [`dependencias.py`](../../src/guarda_tokens/dependencias.py), [`arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`job.inbox`), [`api.py`](../../src/guarda_tokens/api.py) (`POST /api/job`, `GET /api/jobs/inbox`) y [`cli.py`](../../src/guarda_tokens/cli.py) (`gt job-inbox`).
- Pruebas unitarias ampliadas en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py): **12/12 OK** en `2.711s`.

## [0.3.0] — 2026-12-25

### Fase 1: formateador JSON y motor en arbol hibrido
- Creado [`src/guarda_tokens/json_reparador.py`](../../src/guarda_tokens/json_reparador.py) (`reparar_json`, `validar_esquema`) para reparar bloques markdown, texto envolvente, comentarios, comas colgantes y literales Python con errores accionables de 1 linea.
- Creado [`src/guarda_tokens/arbol_motor.py`](../../src/guarda_tokens/arbol_motor.py) (`MotorArbolHibrido`, `listar_arbol_compacto`) con nodos `fs.read` (cache ETag/SHA-256), `fs.tree`, `code.symbols`, `code.search`, `test.verify`, `log.summary`, `data.sql`, `git.gtm` (delegado a `gtm`), `audit.report` y `deps.check`, mas telemetria por nodo.
- Actualizados [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py), [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) (`format-json`, `node`, `read`, `tree`, `deps`) y [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) (`GET /api/nodes`, `GET /api/telemetry`, `POST /api/node`, `POST /api/format-json`).
- Pruebas unitarias ampliadas en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py): **11/11 OK** en `1.070s`.

## [0.2.0] — 2026-12-24

### Privacidad estricta y base de adaptadores multi-agente
- Saneamiento arquitectonico (DRY, KISS, YAGNI): creados [`src/guarda_tokens/configuracion.py`](../../src/guarda_tokens/configuracion.py) (fuente unica de constantes, rutas, overrides `GT_*` y utilidades puras `sha256_texto`, `sha256_archivo`, `abrir_sqlite_ro`, `ahora_utc_iso`) y [`src/guarda_tokens/dependencias.py`](../../src/guarda_tokens/dependencias.py) (registro canonico de modulos internos y delegacion opcional a `gtm` y `node`). Refactorizados `adaptadores.py`, `auditor.py`, `almacen_crudo.py`, `herramientas_ahorro.py`, `api.py`, `cli.py` y `escanear_agentes_locales.py` para reutilizarlos. Sincronizado `__version__ = "0.2.0"`.
- Creado [`src/guarda_tokens/almacen_crudo.py`](../../src/guarda_tokens/almacen_crudo.py) y [`herramientas/ingestar_crudo.py`](../../herramientas/ingestar_crudo.py) para ingestar en `datos/almacen_crudo.db` (ignorado en Git) todo el crudo original de `.jsonl`, `.json`, `.log`, `.db`, `.sqlite` y `.sqlite3` con deduplicacion SHA-256, captura de DDL (`esquemas_sqlite`) y apertura estricta de solo lectura sobre las fuentes externas.
- Anadido `*.salt` a [`.gitignore`](../../.gitignore).
- Creado [`herramientas/escanear_agentes_locales.py`](../../herramientas/escanear_agentes_locales.py) para detectar por solo metadatos (sin leer prompts ni credenciales) 13 agentes/harnesses locales conocidos (`antigravity`, `opencode`, `claude_code`, `codex`, `deepseek_harness`, `comet`, `gemini_cli`, `cursor`, `windsurf`, `cline_roo`, `continue_dev`, `aider`, `copilot_cli`), incluyendo rutas Windows Desktop / MSIX (`LOCALAPPDATA/Claude*`, `LOCALAPPDATA/Packages/Claude_*`, `APPDATA/@deepseek-ai`, `APPDATA/ai.opencode.desktop`, `rune-opencode.stable`, `co.anomaly.opencode`).
- Creado [`src/guarda_tokens/adaptadores.py`](../../src/guarda_tokens/adaptadores.py) con el esquema comun (`EventoNormalizado`, `SesionNormalizada`, `AdaptadorTranscript`), el adaptador real `AdaptadorAntigravity` y las interfaces preparadas `AdaptadorOpenCode` y `AdaptadorClaudeCode`.
- Actualizado [`src/guarda_tokens/auditor.py`](../../src/guarda_tokens/auditor.py) con modo `privacy_strict=True`: omite `prompt_texto`, `comando_o_ruta` y `resumen`, sustituye `conversation_id` y nombres de archivo por hashes SHA-256 cortos con sal local, sanitiza categorias con nombre de archivo (p. ej. `search:.py`) y registra `metadatos_auditoria` y `origen`.
- Actualizados [`src/guarda_tokens/cli.py`](../../src/guarda_tokens/cli.py) (`--privacy-strict`, `--source`, `--salt`, `--list-sources`) y [`src/guarda_tokens/api.py`](../../src/guarda_tokens/api.py) (`privacy_strict`, `source`, `salt` en `POST /api/audit`).
- Anadidas pruebas unitarias para modo estricto y registro de adaptadores en [`tests/test_guarda_tokens.py`](../../tests/test_guarda_tokens.py) (7/7 OK).

## [0.1.0] — 2026-12-24

### Inicializacion del proyecto
- Estructura estandar (`src/guarda_tokens/`, `tests/`, `herramientas/`, `docs/`, `LICENSES/`).
- Doble licencia libre disyuntiva `EUPL-1.2 OR AGPL-3.0-only` y `DCO 1.1`.
- Implementado CLI **`gt`** (`symbols`, `search`, `log`, `verify`, `sql`, `audit`, `report`, `serve`).
- Implementado auditor SQLite v2 (`auditor.py`) con tokens reales (`input_tokens`, `output_tokens`, `cache_read_tokens`), clasificacion fina de comandos y telemetria de `salida_chars` / `exit_code` / `truncados`.
- Implementada API HTTP JSON local (`api.py`) para integracion con Antigravity, OpenCode y otros agentes.
- Suite de pruebas inicial en `tests/test_guarda_tokens.py`.
