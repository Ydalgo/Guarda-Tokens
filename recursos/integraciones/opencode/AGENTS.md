# Instrucciones Obligatorias — Guarda Tokens (`gt`) para OpenCode

Usa siempre el CLI global `gt` (o la API local `http://127.0.0.1:8787`) en lugar de `read`/`shell`/`grep` ruidosos:

- **Simbolos y lectura con ETag:** `gt symbols <archivo>` y `gt read <archivo> --start L1 --end L2 --etag <hash>`.
- **Arbol compacto:** `gt tree <dir> --depth 3 --limit 80`.
- **Busqueda acotada:** `gt search <dir> <regex> --limit 20`.
- **Logs y SQLite:** `gt log <log> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
- **Tests compactos:** `gt verify --unittest-dir tests --unittest-pattern "test_*.py"`.
- **JSON reparable:** `gt format-json "<texto>"` o `POST /api/node`.
- **Git / GitHub:** delegar siempre a `gtm` (o nodo `git.gtm`).
- **Jobs no bloqueantes:** si `POST /api/job` devuelve `202` con `accion_agente: "FINALIZAR_TURNO"`, termina tu turno sin polling y espera el aviso `[JOB <job_id> | correlacion: <etiqueta>]`.
