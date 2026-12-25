# Historial de cambios (CHANGELOG) — Guarda Tokens (`gt`)

El historial detallado por versión se mantiene en [`docs/HISTORIAL/CHANGELOG.md`](docs/HISTORIAL/CHANGELOG.md).

## [Sin publicar]
- **Adaptación completa a NORMA:** `sbom.spdx.json`, estructura estándar (`UNIVERSALES/`, `TECNOLOGIAS/`, `PROCEDIMIENTOS/`, `VERIFICACION/`, `.github/`), documentos universales y sincronización de `docs/ROADMAP.md`.
- **Estadísticas y paralelismo coste 0:** `gt stats`, `GET /api/stats`, `eventos_ahorro`, `eventos_paralelismo` y hook `POST /api/job/turn-released`.
- **Ciclo de vida global no-editable:** `gt setup`, `gt update` (con TTL de 24 h), `gt doctor` y `gt uninstall` (`--dry-run`, `--purge`).
- **Regla Antigravity alineada con `gtm`:** `<!-- gt-version: 1.2.3 -->`.

## [1.2.3] — 2026-12-25
- Autoactualización de integraciones y base del CLI `gt` y API local.
