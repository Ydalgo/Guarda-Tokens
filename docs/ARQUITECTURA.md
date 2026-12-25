# Arquitectura — Guarda Tokens

```text
Agente (Antigravity / OpenCode / Claude Code / Scripts)
         │
         ├──► CLI `gt` (src/guarda_tokens/cli.py)
         └──► API HTTP JSON local (src/guarda_tokens/api.py)
                   │
                   ├──► herramientas_ahorro.py (symbols, search, log, verify, sql)
                   ├──► auditor.py ──► datos/historico_prompts.db (SQLite WAL, gitignore)
                   │         ▲
                   │         └──► adaptadores.py (Antigravity real; OpenCode/Claude Code preparados)
                   └──► almacen_crudo.py ──► datos/almacen_crudo.db (crudo total + DDL, gitignore)
```

- Sin dependencias externas obligatorias (biblioteca estandar Python 3.10+).
- Fuente unica de constantes/overrides: `src/guarda_tokens/configuracion.py`.
- Registro canonico de dependencias y delegacion a `gtm`: `src/guarda_tokens/dependencias.py`.
- Disenado para devolver respuestas JSON minimas y auditar el consumo real de tokens (`input_tokens`, `output_tokens`, `cache_read_tokens`).
- Modo `--privacy-strict` en `auditor.py` para omitir `prompt_texto`, `comando_o_ruta` y `resumen` usando hashes locales con sal.
