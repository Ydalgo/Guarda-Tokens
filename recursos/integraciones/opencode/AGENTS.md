# Regla Estricta y Obligatoria — Triada `gt` + `norma` + `gtm` para OpenCode

> **Prohibido** omitir o sustituir `gt`, `norma` o `gtm` por `read`/`shell`/`grep`/`git`/`gh` directos. Solo se permite fallback nativo si **alguno de los 3 falla o no esta instalado** (solo para ese pilar, reportando el error en 1 linea e intentando `gt doctor` / `gt update --install-missing` si falta).

- **`gt` obligatorio** (CLI global `gt` o `http://127.0.0.1:8787`):
  - **Simbolos y lectura con ETag:** `gt symbols <archivo>` y `gt read <archivo> --start L1 --end L2 --etag <hash>`.
  - **Arbol compacto:** `gt tree <dir> --depth 3 --limit 80`.
  - **Busqueda acotada:** `gt search <dir> <regex> --limit 20`.
  - **Logs y SQLite:** `gt log <log> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
  - **Tests compactos:** `gt verify --unittest-dir tests --unittest-pattern "test_*.py"`.
  - **JSON reparable:** `gt format-json "<texto>"` o `POST /api/node`.
- **`norma` obligatorio:**
  - **Antes de intervenir:** `norma contexto`.
  - **Antes de entregar:** `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad`.
- **`gtm` obligatorio:**
  - **Toda** operacion Git / GitHub se delega en `gtm` (o nodo `git.gtm` de `gt`); prohibido exponer tokens.
- **Jobs no bloqueantes:** si `POST /api/job` devuelve `202` con `accion_agente: "FINALIZAR_TURNO"`, termina tu turno sin polling y espera el aviso `[JOB <job_id> | correlacion: <etiqueta>]`.
