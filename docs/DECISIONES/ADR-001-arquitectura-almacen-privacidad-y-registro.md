# ADR-001: Almacen crudo local, privacidad estricta, adaptadores y registro de dependencias

## 1. Identificacion del componente
- **Nombre:** Arquitectura base saneada de Guarda Tokens (`configuracion`, `dependencias`, `adaptadores`, `almacen_crudo`, `auditor --privacy-strict`).
- **Identificador:** ADR-001
- **Version:** 0.2.0
- **Fecha de creacion:** 2026-12-25
- **Ultima modificacion:** 2026-12-25
- **Estado:** Implementado
- **Ubicacion en el proyecto:** `src/guarda_tokens/configuracion.py`, `src/guarda_tokens/dependencias.py`, `src/guarda_tokens/adaptadores.py`, `src/guarda_tokens/almacen_crudo.py`, `src/guarda_tokens/auditor.py`.
- **Responsable:** Guarda Tokens Contributors.

## 2. Problema y necesidad
Se necesitaba recopilar datos de multiples agentes locales (Antigravity, OpenCode, Codex, DeepSeek Harness, Claude Desktop, Comet) para detectar donde ahorrar tokens mediante programacion, evitando al mismo tiempo:
1. Perder datos originales antes de definir vistas analiticas.
2. Filtrar prompts, rutas o credenciales al compartir informes.
3. Duplicar constantes, hashes SHA-256 y logica SQLite de solo lectura (problema ya sufrido en GuarIdA).

## 3. Analisis de alternativas y decisiones
- **Alternativa A (descartada):** Un unico script monolitico por agente que descarta el crudo. *Inconveniente:* alta duplicidad y perdida irreversible de campos no previstos.
- **Alternativa B (elegida):** Dos capas separadas:
  1. `almacen_crudo.py` (`datos/almacen_crudo.db`, ignorado en Git): guarda el 100 % del crudo y DDL en modo solo lectura sobre los origenes.
  2. `auditor.py` + `adaptadores.py`: vistas normalizadas con modo `--privacy-strict` sin texto libre.
  3. `configuracion.py` + `dependencias.py`: fuente unica de constantes/utilidades puras y registro canonico (delegando Git/GitHub a `gtm`).
- **Consecuencias:** Menor acoplamiento, cero dependencias externas obligatorias, maxima trazabilidad local y exportacion segura de metricas.

## 4. Funcionamiento interno
1. `herramientas/escanear_agentes_locales.py` descubre rutas (incluyendo Windows Desktop/MSIX).
2. `herramientas/ingestar_crudo.py` ingesta archivos en `datos/almacen_crudo.db` abriendo SQLite externos con `abrir_sqlite_ro()`.
3. `gt audit --privacy-strict` consume adaptadores y omite `prompt_texto`, `resumen` y `comando_o_ruta`, usando hashes SHA-256 cortos con sal local.

## 5. Algoritmos y logica de decision
- **Deduplicacion idempotente:** SHA-256 del archivo (`sha256_archivo`) para omitir fuentes sin cambios y SHA-256 por registro (`fuente_id:tabla:indice:payload`) con `INSERT OR IGNORE`.
- **Anonimizacion estricto:** `sha256_texto(f"{sal}:{valor}")[:12]` con prefijo (`conv#`, `arch#`, `obj#`) y sanitizacion de categorias (`search:<ext>`).
- **Limitaciones conocidas:** los adaptadores normalizados de OpenCode y Claude Code siguen en estado `implementado = False` (solo ingeridos en el almacen crudo).

## 6. Eleccion tecnologica
- **Lenguaje:** Python 3.10+, solo biblioteca estandar (`sqlite3`, `hashlib`, `json`, `re`, `pathlib`, `http.server`, `unittest`).
- **Justificacion:** portabilidad total, cero riesgo de dependencias y compatibilidad directa con Windows/Linux.

## 7. Seguridad, rendimiento y mantenimiento
- **Seguridad:** `datos/`, `*.db`, `*.sqlite*`, `*.log`, `*.jsonl` y `*.salt` excluidos en `.gitignore`. Bases externas abiertas exclusivamente en modo solo lectura (`?mode=ro`). La tabla `credential` de OpenCode existe en `datos/almacen_crudo.db`, por lo que nunca debe subirse ni compartirse.
- **Rendimiento:** `PRAGMA journal_mode=WAL` y commits por lotes de 50 archivos (4.475 archivos / 384.664 eventos ingeridos en ~2,5 min).
- **Deuda tecnica conocida:** falta implementar el adaptador normalizado de OpenCode (`session_v2`, `session_message`, `session_part`) y la exclusion opcional de tablas sensibles (`credential`, `account`).

## 8. Integracion y pruebas
- Validado por `tests/test_guarda_tokens.py` (**9/9 pruebas OK** en `1.110s`, ver [`../PRUEBAS/estrategia_pruebas.md`](../PRUEBAS/estrategia_pruebas.md)).

## 9. Historial de cambios y evolucion
| Version | Fecha | Cambio realizado | Motivo | Impacto |
| :--- | :--- | :--- | :--- | :--- |
| 0.2.0 | 2026-12-25 | Creacion de ADR-001 tras saneamiento DRY/KISS/YAGNI | Cumplir `estandar-documentacion` | Trazabilidad completa |

## 10. Referencias y trazabilidad
- **Decisiones relacionadas:** `ADR-001`.
- **Modulos relacionados:** [`../MODULOS/README.md`](../MODULOS/README.md).
- **Algoritmos relacionados:** [`../ALGORITMOS/README.md`](../ALGORITMOS/README.md).
- **Tests relacionados:** [`../PRUEBAS/estrategia_pruebas.md`](../PRUEBAS/estrategia_pruebas.md).
- **Ideas relacionadas:** [`../IDEAS/README.md`](../IDEAS/README.md).
