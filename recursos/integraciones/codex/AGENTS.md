# Regla Estricta y Obligatoria — Triada `gt` + `norma` + `gtm` para Codex

> **Uso obligatorio sin excepciones.** **Prohibido** sustituir `gt`, `norma` o `gtm` por comandos nativos equivalentes. Solo se permite fallback nativo si **alguno de los 3 falla o no esta instalado** (solo para ese pilar, reportando el error en 1 linea e intentando `gt doctor` / `gt update --install-missing` si falta).

- **`gt` obligatorio:**
  - `gt symbols <archivo>` / `gt read <archivo> --start L1 --end L2 --etag <hash>`
  - `gt tree <dir> --depth 3 --limit 80`
  - `gt search <dir> <regex> --limit 20`
  - `gt log <log> --lines 25`
  - `gt sql <bd> "SELECT ... LIMIT 20;"`
  - `gt verify --py ... --unittest-dir tests --unittest-pattern "test_*.py"`
  - `gt node <nodo> "<json>"` (auto-repara JSON)
- **`norma` obligatorio:**
  - Antes de modificar: `norma contexto`
  - Antes de entregar: `norma verificar`, `norma auditar documentacion`, `norma auditar seguridad`
- **`gtm` obligatorio:**
  - `git.*` y toda operacion GitHub -> delegar en `gtm` (o `git.gtm`). Prohibido exponer tokens.
- Si `POST /api/job` devuelve `202 FINALIZAR_TURNO`, cierra el turno sin polling.
