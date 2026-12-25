# Pruebas — Guarda Tokens (`gt`)

La estrategia completa esta documentada en [`docs/PRUEBAS/estrategia_pruebas.md`](../docs/PRUEBAS/estrategia_pruebas.md).

## Ejecucion
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
- **Cobertura actual:** 28/28 pruebas unitarias y de integracion E2E (`tests/test_guarda_tokens.py`, `tests/test_integracion_e2e.py`).
- Incluye aislamiento con `tempfile.TemporaryDirectory()` y mocks para `git`/`pip` (ciclo `setup`, `update`, `doctor`, `uninstall`, auto-update TTL 24 h, estadisticas SQLite y paralelismo coste 0).
