# Instrucciones Obligatorias — Guarda Tokens (`gt`) para Claude Code / Desktop

Usa siempre `gt` (Python stdlib, sin dependencias externas) para operaciones deterministas y `gtm` para Git/GitHub:

- **Explorar y leer:** `gt tree`, `gt symbols`, `gt read --start L1 --end L2 --etag <hash>`.
- **Buscar y depurar:** `gt search --limit 20`, `gt log --lines 25`, `gt sql`.
- **Verificar:** `gt verify` (devuelve solo resumen o fallo corto).
- **Reparar JSON:** `gt format-json` / `POST /api/node`.
- **Git / GitHub:** `gtm` (o nodo `git.gtm`).
- **No polling:** ante `202 Accepted` con `accion_agente: "FINALIZAR_TURNO"`, termina el turno; el aviso llegara como `[JOB <job_id> | correlacion: <etiqueta>]`.
