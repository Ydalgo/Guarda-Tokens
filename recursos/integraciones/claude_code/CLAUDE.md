# Regla de Uso — Guarda Tokens (`gt`) para Claude Code / Desktop

> **Uso de `gt` para ahorro de tokens.** Esta **prohibido** sustituir `gt` por lecturas o busquedas masivas equivalentes cuando `gt` esta disponible. **`norma` y `gtm` son opcionales**: no es obligatorio tenerlos ni descargarlos automaticamente.

- **`gt` obligatorio** (Python stdlib, sin dependencias externas):
  - **Explorar y leer:** `gt tree`, `gt symbols`, `gt read --start L1 --end L2 --etag <hash>`.
  - **Buscar y depurar:** `gt search --limit 20`, `gt log --lines 25`, `gt sql`.
  - **Verificar:** `gt verify` (devuelve solo resumen o fallo corto).
  - **Reparar JSON:** `gt format-json` / `POST /api/node`.
- **`norma` opcional (solo si esta instalado):**
  - Antes de modificar: `norma contexto`. Antes de entregar: `norma verificar`, `norma auditar documentacion`, `norma auditar seguridad`.
- **`gtm` opcional (solo si esta instalado):**
  - Git / GitHub: puedes delegar en `gtm` (o nodo `git.gtm`). Prohibido exponer tokens.
- **No polling:** ante `202 Accepted` con `accion_agente: "FINALIZAR_TURNO"`, termina el turno; el aviso llegara como `[JOB <job_id> | correlacion: <etiqueta>]`.
