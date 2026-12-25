# Regla Estricta y Obligatoria — Triada `gt` + `norma` + `gtm` para Claude Code / Desktop

> **Uso obligatorio sin excepciones.** **Prohibido** sustituir `gt`, `norma` o `gtm` por herramientas nativas equivalentes. Solo se permite fallback nativo si **alguno de los 3 falla o no esta instalado** (solo para ese pilar, reportando el error en 1 linea e intentando `gt doctor` / `gt update --install-missing` si falta).

- **`gt` obligatorio** (Python stdlib, sin dependencias externas):
  - **Explorar y leer:** `gt tree`, `gt symbols`, `gt read --start L1 --end L2 --etag <hash>`.
  - **Buscar y depurar:** `gt search --limit 20`, `gt log --lines 25`, `gt sql`.
  - **Verificar:** `gt verify` (devuelve solo resumen o fallo corto).
  - **Reparar JSON:** `gt format-json` / `POST /api/node`.
- **`norma` obligatorio:**
  - **Antes de modificar:** `norma contexto`.
  - **Antes de entregar:** `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad`.
- **`gtm` obligatorio:**
  - **Git / GitHub:** toda operacion va a `gtm` (o nodo `git.gtm`). Prohibido exponer tokens.
- **No polling:** ante `202 Accepted` con `accion_agente: "FINALIZAR_TURNO"`, termina el turno; el aviso llegara como `[JOB <job_id> | correlacion: <etiqueta>]`.
