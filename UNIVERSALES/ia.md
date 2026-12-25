# Seguridad IA y Model Card — Guarda Tokens (`gt`)

## Model Card
- **¿Contiene modelos de IA propios?** **No.** `gt` es una herramienta determinista en Python puro (sin pesos, sin inferencia local y sin llamadas propias a LLMs).
- **Rol en flujos de IA:** actua como CLI / API local de apoyo consumida por agentes externos (Antigravity, OpenCode, Codex, Claude Code) para reducir tokens de contexto y evitar polling.

## Evaluacion de amenazas (threat modeling)
| Amenaza | Aplicabilidad y mitigacion |
| :--- | :--- |
| **Prompt injection** | Los contenidos leidos por `gt read`/`gt search`/`gt log` son datos no confiables de repositorios locales; `gt` los devuelve acotados en JSON sin ejecutarlos. |
| **Tool abuse** | `gt sql` solo acepta `SELECT` de solo lectura; las bases externas se abren con `?mode=ro`; `gt serve` escucha en loopback `127.0.0.1`. |
| **Data poisoning** | `almacen_crudo.db` es append-only/idempotente por SHA-256; `estadisticas_ahorro.db` no almacena contenido ni instrucciones. |
| **Model extraction** | No aplica (no existen modelos propios ni endpoints de inferencia). |
| **Red teaming / regresiones** | Verificado mediante la bateria automatizada en `tests/` (28/28 OK) y `norma auditar seguridad`. |
