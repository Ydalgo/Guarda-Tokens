# Regla de Uso — Guarda Tokens (`gt`) para Codex

> **Uso de `gt` para ahorro de tokens.** Esta **prohibido** sustituir `gt` por comandos masivos equivalentes cuando `gt` esta disponible. **`norma` y `gtm` son opcionales**: no es obligatorio tenerlos ni descargarlos automaticamente.

- **`gt` obligatorio:**
  - `gt symbols <archivo>` / `gt read <archivo> --start L1 --end L2 --etag <hash>`
  - `gt tree <dir> --depth 3 --limit 80`
  - `gt search <dir> <regex> --limit 20`
  - `gt log <log> --lines 25`
  - `gt sql <bd> "SELECT ... LIMIT 20;"`
  - `gt verify --py ... --unittest-dir tests --unittest-pattern "test_*.py"`
  - `gt node <nodo> "<json>"` (auto-repara JSON)
- **`norma` opcional (solo si esta instalado):**
  - Antes de modificar: `norma contexto`
  - Antes de entregar: `norma verificar`, `norma auditar documentacion`, `norma auditar seguridad`
- **`gtm` opcional (solo si esta instalado):**
  - `git.*` y operaciones GitHub -> delegar en `gtm` (o `git.gtm`). Prohibido exponer tokens.
- Si `POST /api/job` devuelve `202 FINALIZAR_TURNO`, cierra el turno sin polling.
