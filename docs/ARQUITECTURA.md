# Arquitectura — Guarda Tokens

```text
Agente (Antigravity / OpenCode / Scripts)
         │
         ├──► CLI `gt` (src/guarda_tokens/cli.py)
         └──► API HTTP JSON local (src/guarda_tokens/api.py)
                   │
                   ├──► herramientas_ahorro.py (symbols, search, log, verify, sql)
                   └──► auditor.py ──► datos/historico_prompts.db (SQLite WAL, gitignore)
```

- Sin dependencias externas (biblioteca estandar Python 3.10+).
- Disenado para devolver respuestas JSON minimas y auditar el consumo real de tokens (`input_tokens`, `output_tokens`, `cache_read_tokens`).
