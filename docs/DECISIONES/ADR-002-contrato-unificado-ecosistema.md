# ADR-002: Contrato unificado del ecosistema (`gt/v1`), `doctor` y delegacion `norma.run`

- **Estado:** Aceptada
- **Fecha:** 2026-12-25
- **Ambito:** `gt` (Guarda Tokens) en interoperabilidad con `gtm` (GitHub Token Manager) y `norma` (NORMA).

## 1. Que es
Una capa minima (`src/guarda_tokens/ecosistema.py`) y extensiones de CLI/API/arbol en `gt` para alinear los tres pilares locales (`gt`, `gtm` y `norma`) bajo convenciones compartidas de versionado, diagnostico, formato compacto y delegacion sin acoplamiento duro.

## 2. Por que existe
La auditoria de los tres proyectos detecto fricciones concretas para agentes y scripts:
- `gtm` emite `{"schema": "gtm/v1", "ok": bool, ...}`, soporta `-V`/`--version`, `version` y `doctor`, y escribe errores en `stderr`.
- `norma` emite `{"version": 1, "tipo": ..., "estado": ..., "resumen": ..., "incidencias": ..., "evidencia": ...}` en 1 linea (`--modo vibecoding`), pero carece de `--version`/`version`/`doctor`.
- `gt` no tenia `-V`/`--version`, `version`, `doctor`, `--compact` ni `--envelope`, y solo declaraba/delegaba `gtm` y `node` sin reconocer a `norma`.

## 3. Alternativas evaluadas
1. **Mantener cada CLI con su formato propio:** rechazada porque obliga a cada agente y futura app a aprender tres contratos distintos.
2. **Cambiar el formato por defecto de `gt` rompiendo salida plana:** rechazada por riesgo de romper scripts y pruebas existentes.
3. **Evolucion retrocompatible con flags globales opt-in (`--envelope`, `--compact`) + subcomandos comunes (`version`, `doctor`) + delegacion `norma.run`:** **elegida**.

## 4. Que se eligio
- **Flags globales** (antes del subcomando, como `gtm` y `norma`): `-V`/`--version`, `--compact`, `--envelope`.
- **Subcomandos comunes**: `gt version` y `gt doctor` (ademas de `GET /api/doctor`).
- **Envelope `gt/v1`** (via `--envelope`): `{"schema": "gt/v1", "ok": bool, "tool": "gt", "version": "...", "command": "...", "data": ...}` (y campo `error: {code, message, sugerencia}` cuando `ok` es `false`).
- **Delegacion limpia**: `norma` declarado en `HERRAMIENTAS_EXTERNAS_OPCIONALES`, helper compartido `_delegar_cli` (con parseo automatico `json_data` cuando la salida es JSON) y nodos `norma.run` y `eco.doctor` en `MotorArbolHibrido`.

## 5. Como funciona realmente
- `cli.py` ejecuta la logica normal del subcomando, evalua `ok = bool(res.get("ok", True))`, opcionalmente envuelve con `envolver_salida()` y serializa en 1 linea con `--compact` o indentado por defecto.
- `ecosistema.diagnosticar_ecosistema()` valida Python >= 3.10, permisos de escritura en `RUTA_DATOS_DEFECTO` y `RUTA_DIR_JOBS`, y existencia en `PATH` de `gtm`, `norma` y `node`.
- `_delegar_cli()` ejecuta `subprocess.run` con `encoding="utf-8", errors="replace"`, timeout duro y parseo seguro de JSON a `json_data`.

## 6. Algoritmos y estructuras usadas
- Validacion determinista de escritura en disco mediante archivo efimero `.gt_doctor_write_check` eliminado en el acto.
- Deteccion de ejecutables via `shutil.which` sin rutas hardcodeadas.

## 7. Tecnologia
Python 3.10+, solo biblioteca estandar (`argparse`, `json`, `platform`, `shutil`, `subprocess`, `sys`, `pathlib`).

## 8. Riesgos y mitigaciones
- **Riesgo:** `gt doctor` en entornos read-only podria devolver `ok: false` si `datos/` no es escribible. **Mitigacion:** mensaje accionable en `recomendaciones` indicando `GT_DATA_DIR`.
- **Riesgo:** Salida de `norma` muy grande truncada a `MAX_DETALLE_CHARS`. **Mitigacion:** `_delegar_cli` expone `json_data` parseado del `stdout` completo antes de recortar `salida` de texto plano.

## 9. Pruebas que pasa
- Unitarias: `test_configuracion_y_registro_dependencias`, `test_ecosistema_contrato_unificado_y_doctor`.
- E2E: `test_cli_comandos_principales` (`gt version`, `gt doctor`, `gt --compact --envelope deps`, `gt --version`) y `test_api_http_nodos_etag_json_reparado_y_jobs` (`GET /api/doctor`).

## 10. Evolucion
Siguiente paso recomendado en los repositorios hermanos: alinear `gtm` (anadir `--compact` y conocimiento de `gt`/`norma` en `gtm doctor`) y `norma` (anadir `-V`/`--version`, `version`, `doctor` y delegacion opcional a `gt`/`gtm`).
