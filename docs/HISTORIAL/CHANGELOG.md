# Historial de Cambios (CHANGELOG) — Guarda Tokens

## [0.1.0] — 2026-12-24

### Inicializacion del proyecto
- Estructura estandar (`src/guarda_tokens/`, `tests/`, `herramientas/`, `docs/`, `LICENSES/`).
- Doble licencia libre disyuntiva `EUPL-1.2 OR AGPL-3.0-only` y `DCO 1.1`.
- Implementado CLI **`gt`** (`symbols`, `search`, `log`, `verify`, `sql`, `audit`, `report`, `serve`).
- Implementado auditor SQLite v2 (`auditor.py`) con tokens reales (`input_tokens`, `output_tokens`, `cache_read_tokens`), clasificacion fina de comandos y telemetria de `salida_chars` / `exit_code` / `truncados`.
- Implementada API HTTP JSON local (`api.py`) para integracion con Antigravity, OpenCode y otros agentes.
- Suite de pruebas inicial en `tests/test_guarda_tokens.py`.
