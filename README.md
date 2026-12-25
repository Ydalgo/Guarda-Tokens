# Guarda Tokens (`gt`)

> **Auditor de tokens, estadísticas persistentes en SQLite y caja de herramientas JSON compactas para agentes de programación.** Mide el consumo real en tus sesiones locales (Antigravity, OpenCode, Codex, Claude Code) y ofrece el CLI **`gt`** y una **API HTTP JSON local** para sustituir lecturas masivas, búsquedas ruidosas y *polling* innecesario por respuestas mínimas.

[![Licencia: EUPL-1.2 OR AGPL-3.0-only](https://img.shields.io/badge/License-EUPL--1.2%20OR%20AGPL--3.0--only-blue.svg)](LICENSING.md)
[![DCO](https://img.shields.io/badge/DCO-1.1-blue.svg)](DCO)
![Estado](https://img.shields.io/badge/estado-CLI%20gt%20%2B%20API%20JSON%20Local-brightgreen)
![Plataforma](https://img.shields.io/badge/plataforma-Linux%20%7C%20Windows%20%7C%20macOS-lightgrey)
[![Invítame a un café](https://img.shields.io/badge/%E2%98%95%20Inv%C3%ADtame%20a%20un%20caf%C3%A9-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/ydalgo)

---

## Instalación en 1 paso (global no-editable)

Descarga o clona `main` y ejecuta el instalador de tu sistema:

- **Windows (PowerShell):**
  ```powershell
  .\instalar.ps1
  ```
- **Linux / macOS:**
  ```bash
  chmod +x instalar.sh && ./instalar.sh
  ```

Qué hace el instalador automáticamente:
1. Comprueba **Python 3.10+** (único requisito en tiempo de ejecución; **0 dependencias PyPI obligatorias**).
2. Instala **`gt`** de forma global **no-editable** en `site-packages` (si falta `setuptools` al compilar el wheel, reintenta con `pip install .`).
3. Ejecuta **`gt setup`** (guarda la ruta del repo origen e integra automáticamente Antigravity, OpenCode, Codex o Claude Code si están instalados) y **`gt doctor`**.

*(Dependencias opcionales: `git` solo para autoactualización con `gt update`; `node` solo para `gt verify --js`.)*

---

## Ciclo de vida único (4 comandos)

| Operación | Comando | Qué hace |
| :--- | :--- | :--- |
| **Instalar / configurar** | `gt setup` | Guarda `project_root`, instala el wheel global no-editable e integra agentes detectados. |
| **Actualizar** | `gt update` *(y auto-check cada **24 h**)* | Ejecuta `git pull --ff-only`, reinstala el wheel global no-editable y resincroniza integraciones (`GT_NO_AUTO_UPDATE=1` para desactivar). |
| **Verificar** | `gt doctor` | Comprueba modo de instalación (`global_no_editable`), rutas, BD de estadísticas, herramientas opcionales e integraciones. |
| **Desinstalar** | `gt uninstall` | Elimina integraciones, puntero y paquete pip; **preserva estadísticas/datos** salvo `--purge` (`--dry-run` para simular). |

---

## Qué resuelve

En sesiones largas de programación asistida por IA, la mayor parte del consumo no está en la respuesta final, sino en:
- Lecturas repetidas de archivos enormes (`read_file`) → **`gt read`**, **`--symbol`**, **`read-batch`**, **cache ETag persistente** y **diff en memoria** (`gt serve`).
- Búsquedas con salidas gigantes → **`gt search --group`** (agrupado por archivo).
- Ejecuciones de tests que vuelcan cientos de líneas → **`gt verify`** (resumen JSON compacto).
- Turnos extra por *polling* (`manage_task:status`) → **`POST /api/job`** (`202 Accepted` → `FINALIZAR_TURNO` sin polling).
- Falta de visibilidad real → **`gt stats`** (BD SQLite persistente de tokens baseline vs gastados y paralelismo coste 0).

---

## Uso del comando `gt`

`gt` emite **JSON compacto en 1 línea por defecto** (usa `--pretty` para lectura humana o `--envelope` para sobre `gt/v1`):

```bash
# 1. Leer una funcion/clase concreta en 1 llamada (con cache ETag persistente)
gt read src/mi_modulo.py --symbol mi_funcion
gt read src/mi_modulo.py --start 1 --end 80     # relecturas sin cambios -> sin_cambios: true
gt read src/mi_modulo.py --fresh                # fuerza lectura completa

# 2. Lectura en lote en 1 solo proceso Python
gt read-batch src/a.py:1-40 src/b.py#ClaseX

# 3. Mapa AST/regex de simbolos (tambien con cache ETag)
gt symbols src/mi_modulo.py

# 4. Busqueda rapida agrupada por archivo (ahorra ~30-40 % frente a hits planos)
gt search src "patron_regex" --group --limit 20 --ext .py

# 5. Arbol compacto, logs, verificacion y SQL de solo lectura
gt tree . --depth 3 --limit 80
gt log datos/logs/app.log --lines 20
gt verify --py src/a.py --js src/app.js --unittest-dir tests --unittest-pattern "test_*.py"
gt sql datos/mi_base.db "SELECT * FROM tabla LIMIT 5;"

# 6. Estadisticas reales de ahorro y paralelismo (SQLite en carpeta de datos del usuario)
gt stats
gt stats --days 7 --recent 10

# 7. Auditar sesiones locales y generar informe de fugas de tokens
gt audit --project "MiProyecto"
gt report

# 8. Iniciar API HTTP JSON local para Antigravity / OpenCode / scripts
gt serve --host 127.0.0.1 --port 8787
```

---

## Separación código / datos

- **Código:** `site-packages` (paquete global no-editable, seguro de reinstalar).
- **Configuración (`project_root`, `ultimo_auto_update`):** `%APPDATA%\guarda-tokens\config.json` (Windows) · `~/.config/guarda-tokens/config.json` (Linux/macOS).
- **Estadísticas y caché ETag (`estadisticas_ahorro.db`):** `%LOCALAPPDATA%\guarda-tokens\` (Windows) · `~/.local/share/guarda-tokens/` (Linux/macOS). Overrides: `GT_CONFIG_DIR`, `GT_USER_DATA_DIR`, `GT_PROJECT_ROOT`, `GT_STATS_DB`, `GT_STATS_ENABLED=0`.

---

## Endpoints de la API local (`gt serve`)

| Método | Ruta | Función |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Estado y versión del servicio |
| `GET` | `/api/doctor` | Diagnóstico completo de instalación e integraciones |
| `GET` | `/api/stats` | Estadísticas de ahorro de tokens y paralelismo |
| `GET` | `/api/symbols?path=<archivo>` | Mapa compacto de símbolos y líneas |
| `GET` | `/api/search?dir=<ruta>&pattern=<regex>&limit=25` | Búsqueda compacta en JSON |
| `GET` | `/api/log?path=<log>&lines=25` | Resumen de errores/avisos y últimas líneas |
| `GET` | `/api/report?db_path=<db>&limit=12` | Informe de fugas de tokens desde SQLite |
| `GET` | `/api/jobs/inbox?clean=1` | Avisos consolidados de jobs terminados |
| `POST` | `/api/node` | Ejecuta cualquier nodo (`fs.read`, `fs.read_batch`, `code.symbols`, etc.) |
| `POST` | `/api/job` | Ejecuta o encola tarea no bloqueante (`202` → `FINALIZAR_TURNO`) |
| `POST` | `/api/job/turn-released` | Hook nativo de host (coste 0 tokens) para confirmar paralelismo |
| `POST` | `/api/verify` | Ejecuta `py_compile`, `node --check` y `unittest` |
| `POST` | `/api/audit` | Indexa `transcript.jsonl` en SQLite local |
| `POST` | `/api/sql` | Consulta `SELECT` de solo lectura |

---

## Privacidad y seguridad

- **100 % local:** ninguna base de datos, log ni transcript sale de tu máquina.
- **`estadisticas_ahorro.db`** no guarda contenidos de archivos, prompts, rutas completas ni secretos (solo hashes SHA-256 cortos y tamaños numéricos).
- `.gitignore` bloquea `datos/`, `*.db`, `*.log`, `*.jsonl`, `.env*`, `runtime/` y `compilaciones/`.

---

## Licencia

Doble licencia libre disyuntiva **`EUPL-1.2 OR AGPL-3.0-only`**. Consulta [`LICENSE`](LICENSE) y [`LICENSING.md`](LICENSING.md).
