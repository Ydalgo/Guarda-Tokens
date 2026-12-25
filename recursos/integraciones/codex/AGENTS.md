# Instrucciones Obligatorias — Guarda Tokens (`gt`) para Codex

Prioriza `gt` (1 peticion -> 1 JSON compacto) para ahorrar contexto y `gtm` para Git/GitHub:

- `gt symbols <archivo>` / `gt read <archivo> --start L1 --end L2 --etag <hash>`
- `gt tree <dir> --depth 3 --limit 80`
- `gt search <dir> <regex> --limit 20`
- `gt log <log> --lines 25`
- `gt sql <bd> "SELECT ... LIMIT 20;"`
- `gt verify --py ... --unittest-dir tests --unittest-pattern "test_*.py"`
- `gt node <nodo> "<json>"` (auto-repara JSON)
- `git.*` -> delegar en `gtm`
- Si `POST /api/job` devuelve `202 FINALIZAR_TURNO`, cierra el turno sin polling.
