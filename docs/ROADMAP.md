# Roadmap — Guarda Tokens (`gt`)

> Hoja de ruta basada en datos reales del almacen crudo local (`datos/almacen_crudo.db`: 384.664 eventos, ~10.575 M de `cache_read_tokens` entre Antigravity y OpenCode) y en los principios **DRY, KISS y YAGNI**.

```mermaid
flowchart LR
    F0["Fase 0: Base saneada (HECHO)"] --> F1["Fase 1: Motor hibrido + JSON (HECHO)"]
    F1 --> F2["Fase 2: Protocolo no bloqueante (HECHO)"]
    F2 --> F3["Fase 3: Adaptadores reales (HECHO)"]
    F3 --> F4["Fase 4: Metricas y release (HECHO)"]
```

---

## Fase 0 — Base saneada y almacen crudo *(Completada)*
- [x] CLI `gt` (`symbols`, `search`, `log`, `verify`, `sql`, `audit`, `report`, `serve`) y API HTTP JSON local.
- [x] Modo `--privacy-strict` con hashes SHA-256 locales (`conv#`, `arch#`, `obj#`) y sanitizacion de categorias.
- [x] Escaner multi-agente (13 agentes, incluyendo rutas Windows Desktop/MSIX) y almacen crudo idempotente (`almacen_crudo.py`).
- [x] Saneamiento arquitectonico: [`configuracion.py`](../src/guarda_tokens/configuracion.py) y [`dependencias.py`](../src/guarda_tokens/dependencias.py).
- [x] Cumplimiento `estandar-documentacion` (`ADR-001`, indices `docs/*/README.md`, `PRUEBAS/estrategia_pruebas.md`, 9/9 tests OK).

---

## Fase 1 — Formateador JSON y motor en arbol hibrido *(Completada)*
- [x] **`src/guarda_tokens/json_reparador.py`:** extraccion de bloques ```` ```json ````, limpieza de comas colgantes/comentarios, normalizacion de `True/False/None` y comillas simples, validacion de esquema y errores accionables de 1 linea.
- [x] **`src/guarda_tokens/arbol_motor.py`:** router hibrido por dominio (`fs.*`, `code.*`, `test.*`, `log.*`, `data.*`, `git.*`, `audit.*`, `deps.*`) con telemetria por nodo.
- [x] **`fs.read` con cache `ETag`:** responde `{"sin_cambios": true}` ante relecturas (ataca el 85,5 % de relecturas en Antigravity y 49,8 % en OpenCode).
- [x] **`fs.tree`:** arbol compacto sin ruido (sustituye `fs:listar`).
- [x] **Delegacion `git.*` → `gtm`:** valida el sobre JSON y delega en GitHub Token Manager sin duplicar logica ni credenciales.
- [x] Registro de nuevos modulos en `dependencias.py`, pruebas unitarias (11/11 OK) y actualizacion documental.

---

## Fase 2 — Protocolo de comunicacion no bloqueante (`job.*`) *(Completada)*
- [x] **`src/guarda_tokens/jobs.py`:** cola persistente en `datos/jobs/<job_id>.json` con `sync_wait_ms` (8.000 ms), `timeout_s` duro (120 s) y `max_reintentos: 0`.
- [x] Contrato `202 Accepted` explicito (`estado: "asincrono_no_bloqueante"`, `accion_agente: "FINALIZAR_TURNO"`, `polling_permitido: false`) con correlacion por `job_id` + etiqueta del prompt origen.
- [x] *Watcher* local (0 tokens) con *coalescing* para emitir un unico sobre compacto (`< 500 chars`) al finalizar o vencer `timeout_s` (eliminando las 1.705 llamadas `manage_task:status`).
- [x] Fallback universal por bandeja (`datos/jobs/bandeja/<job_id>.json`), endpoints `POST /api/job`, `GET /api/jobs/inbox`, nodo `job.inbox` y `gt job-inbox`.

---

## Fase 3 — Adaptadores reales y depuracion de datos sensibles *(Completada)*
- [x] Implementar `AdaptadorOpenCode` leyendo `session_v2` y `session_part` (compatible con `--privacy-strict`).
- [x] Exclusion configurable de tablas sensibles (`TABLAS_SENSIBLES_DEFECTO`: `credential`, `account`, `account_state`, `auth`, `oauth_token`) en `almacen_crudo.py` y `ingestar_crudo.py --excluir-sensibles`.
- [ ] Evaluar adaptador `codex` si aparecen sesiones JSONL completas con tokens.

---

## Fase 4 — Metricas de ahorro antes/despues y distribucion *(Completada)*
- [x] Seccion `ahorro_estimado` en `gt report` / `GET /api/report` (`relecturas_evitables`, `pct_relecturas`, `polling_evitable`, `tokens_evitables_est` y desglose `por_nodo`).
- [x] Suite completa verificada (**14/14 OK**) y documentacion conforme a `estandar-documentacion`.
- [x] Publicar commit/push/release en `Ydalgo/Guarda-Tokens` (nunca incluir `datos/`, `*.db` ni `*.salt`).

---

## Fase 5 — Estadisticas persistentes, ciclo global y paralelismo coste 0 *(Completada)*
- [x] **`src/guarda_tokens/estadisticas.py`:** BD SQLite en modo WAL (`%LOCALAPPDATA%\guarda-tokens\estadisticas_ahorro.db`, `GT_STATS_DB`) con ahorro real medido (`fs.read`, `code.symbols`, `log.summary`, `test.verify`), privacidad estricta y fallback `?mode=ro&immutable=1`.
- [x] **Medicion de paralelismo coste 0:** tabla `eventos_paralelismo` con sellos `inicio_utc`, `retorno_202_utc`, `fin_bg_utc`, `turno_liberado_utc`, `tiempo_bg_desacoplado_ms` vs `tiempo_paralelo_confirmado_ms`, y hook nativo `POST /api/job/turn-released`.
- [x] **Ciclo de vida global no-editable (paridad con `gtm` y `norma`):** `gt setup`, `gt update` (reinstalacion no-editable + TTL 24 h), `gt doctor` y `gt uninstall` (`--dry-run`, `--purge`).
- [x] **Regla Antigravity alineada con `gtm`:** `<!-- gt-version: 1.2.3 -->` y formato compacto de 3 puntos.
- [x] Suite ampliada y verificada (**28/28 OK**).


<!-- NORMA:AUTO:START -->
## 2. Fases

### Fase 0 - Fundacion
>Fundacion del proyecto: AGENTS.md, INDICE.md, niveles UNIVERSALES/TECNOLOGIAS/PROCEDIMIENTOS/VERIFICACION

- [ ] *Sin tareas asignadas*

### Fase 1 - Contenido semilla
>Contenido semilla: normas universales, tecnologias, procedimientos, criterios de verificacion

- [ ] *Sin tareas asignadas*

### Fase 2 - Funciones de normas
>Funciones de normas: esquema v1, 19 acciones CLI, 17 herramientas MCP, API formal, personalizacion, adoptar

- [ ] *Sin tareas asignadas*

### Fase 2.1 - Coherencia y pruebas
>Coherencia y pruebas: seccion Reglas, recuentos sincronizados, tokens en MCP, suite 27 tests en CI

- [ ] *Sin tareas asignadas*

### Fase 3 - Adopcion
>Adopcion: repositorio publico, DCO, PQC, licencia/estructura, adoptar, primer proyecto real (GTM)

- [ ] *Sin tareas asignadas*

### Fase 4 - Consolidacion
>Consolidacion: baterias genericas, verificar real, SBOM/SEC-SUP, controles v2, fragmentacion niveles, auditoria seguridad, renombrar, limite ficheros, NORMA-SEC-001

- [ ] *Sin tareas asignadas*

### Fase 4.1 - Automatizacion roadmap/CHANGELOG
>Automatizacion determinista roadmap/CHANGELOG desde BD: fases<->tareas, tasks COMPLETED->releases, vistas activos/completados, event log, CLI/MCP sync, check en verificar

- [ ] *Sin tareas asignadas*

## Activos

*Sin tareas activas*

## Completados

*Sin tareas completadas*

<!-- NORMA:AUTO:END -->