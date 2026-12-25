# Modulos — Guarda Tokens

Indice de modulos de `src/guarda_tokens/`.

- `configuracion.py` — Fuente unica de constantes, rutas, overrides `GT_*` y utilidades puras (`ahora_utc_iso`, `sha256_texto`, `sha256_archivo`, `abrir_sqlite_ro`).
- `dependencias.py` — Registro canonico de modulos internos y herramientas externas opcionales (`gtm`, `node`).
- `json_reparador.py` — Formateador/reparador determinista de JSON y validacion de esquemas.
- `arbol_motor.py` — Motor en arbol hibrido con `fs.read` (cache ETag), `fs.tree`, `git.gtm`, `job.inbox` y telemetria por nodo.
- `jobs.py` — Protocolo no bloqueante `job.*` con persistencia, contrato `202 FINALIZAR_TURNO`, correlacion por `job_id` y bandeja coalesced.
- `adaptadores.py` — Contrato normalizado multi-agente (`AdaptadorAntigravity` y `AdaptadorOpenCode` reales; `AdaptadorClaudeCode` preparado).
- `auditor.py` — Auditoria SQLite con tokens reales y modo `--privacy-strict`.
- `almacen_crudo.py` — Almacen SQLite crudo idempotente (`datos/almacen_crudo.db`, ignorado en Git).
- `estadisticas.py` — Registro estadistico SQLite del ahorro real de tokens en cada uso de `gt` (`~/.guarda-tokens/estadisticas_ahorro.db`, `gt stats`, `/api/stats`).
- `herramientas_ahorro.py` — Micro-herramientas JSON compactas (`symbols`, `search`, `log`, `verify`, `sql`).
- `api.py` — API HTTP JSON local ligera.
- `cli.py` — Interfaz de linea de comandos `gt`.

*(Las fichas individuales de 10 secciones se iran completando al estabilizar cada modulo.)*
