# Arquitectura Universal — Guarda Tokens (`gt`)

La arquitectura detallada del repositorio esta documentada en [`docs/ARQUITECTURA.md`](../docs/ARQUITECTURA.md), [`docs/ECOSISTEMA_V1.md`](../docs/ECOSISTEMA_V1.md) y [`docs/DECISIONES/`](../docs/DECISIONES/README.md).

## Principios
- **Cero dependencias externas obligatorias:** solo biblioteca estandar de Python 3.10+.
- **Separacion codigo / datos:** paquete global no-editable en `site-packages`; configuracion en `%APPDATA%\guarda-tokens` (`~/.config/guarda-tokens`) y datos/estadisticas en `%LOCALAPPDATA%\guarda-tokens` (`~/.local/share/guarda-tokens`).
- **Ciclo de vida unico:** `setup`, `update` (TTL 24 h), `doctor` y `uninstall` (`--dry-run`, `--purge`).
