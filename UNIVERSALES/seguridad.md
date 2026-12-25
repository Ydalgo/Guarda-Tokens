# Seguridad Universal — Guarda Tokens (`gt`)

## Controles principales
- **Privacidad estricta:** `datos/`, `*.db`, `*.sqlite*`, `*.log`, `*.jsonl`, `*.salt`, `.env*` y claves estan excluidos en `.gitignore`. Nunca se almacenan contenidos literales, prompts ni secretos en `estadisticas_ahorro.db`.
- **Solo lectura sobre fuentes externas:** las bases SQLite de agentes externos se abren estrictamente con `?mode=ro` (y fallback `?mode=ro&immutable=1` en lectura de estadisticas dentro de sandboxes).
- **API local:** `gt serve` escucha por defecto en `127.0.0.1` (loopback) y solo permite `SELECT` de solo lectura en `gt sql` / `POST /api/sql`.
- **Cadena de suministro (SBOM):** inventario SPDX 2.3 mantenido en [`sbom.spdx.json`](../sbom.spdx.json).
