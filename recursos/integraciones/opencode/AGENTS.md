# Regla de Uso — Guarda Tokens (`gt`) para OpenCode

> **Prohibido** sustituir `gt` por `read`/`shell`/`grep` masivos cuando `gt` esta disponible. **`norma` y `gtm` son opcionales**: no es obligatorio tenerlos ni descargarlos automaticamente.

- **`gt` obligatorio** (CLI global `gt` o URL dinamica via `gt api-url` / `datos/runtime.json`, defecto `http://127.0.0.1:8787`):
  - **Simbolos y lectura con ETag:** `gt symbols <archivo>` y `gt read <archivo> --start L1 --end L2 --etag <hash>`.
  - **Arbol compacto:** `gt tree <dir> --depth 3 --limit 80`.
  - **Busqueda acotada:** `gt search <dir> <regex> --limit 20`.
  - **Logs y SQLite:** `gt log <log> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
  - **Tests compactos:** `gt verify --unittest-dir tests --unittest-pattern "test_*.py"`.
  - **JSON reparable:** `gt format-json "<texto>"` o `POST /api/node`.
- **`norma` opcional (solo si esta instalado):**
  - **Antes de intervenir:** `norma contexto`.
  - **Antes de entregar:** `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad`.
- **`gtm` opcional (solo si esta instalado):**
  - Operaciones Git / GitHub -> delegar en `gtm` (o nodo `git.gtm` de `gt`); prohibido exponer tokens.
- **Jobs no bloqueantes:** si `POST /api/job` devuelve `202` con `accion_agente: "FINALIZAR_TURNO"`, termina tu turno sin polling y espera el aviso `[JOB <job_id> | correlacion: <etiqueta>]`.
