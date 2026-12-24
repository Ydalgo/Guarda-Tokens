# Guarda Tokens (`gt`)

> **Auditor de tokens y caja de herramientas JSON compactas para agentes de programacion.** Mide el consumo real en tus sesiones locales (Antigravity, OpenCode, etc.) y ofrece el CLI **`gt`** y una **API HTTP JSON local** para sustituir lecturas masivas, búsquedas ruidosas y *polling* innecesario por respuestas estructuradas mínimas.

[![Licencia: EUPL-1.2 OR AGPL-3.0-only](https://img.shields.io/badge/License-EUPL--1.2%20OR%20AGPL--3.0--only-blue.svg)](LICENSING.md)
[![DCO](https://img.shields.io/badge/DCO-1.1-blue.svg)](DCO)
![Estado](https://img.shields.io/badge/estado-CLI%20gt%20%2B%20API%20JSON%20Local-brightgreen)
![Plataforma](https://img.shields.io/badge/plataforma-Linux%20%7C%20Windows-lightgrey)
[![Invítame a un café](https://img.shields.io/badge/%E2%98%95%20Inv%C3%ADtame%20a%20un%20caf%C3%A9-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/ydalgo)

---

## Qué resuelve

En sesiones largas de programación asistida por IA, la mayor parte del consumo no está en la respuesta final, sino en:
- Lecturas repetidas de archivos enormes (`read_file`)
- Búsquedas sin `ripgrep` con salidas gigantes
- Ejecuciones de tests (`unittest`/`pytest`) que vuelcan cientos de líneas
- Turnos extra provocados por *polling* (`manage_task:status`) que re-envían todo el historial (`cache_read_tokens`)

**`Guarda Tokens`** ataca las dos caras del problema sin dependencias externas (solo biblioteca estándar de Python 3.10+):
1. **Auditoría SQLite local (`gt audit` / `gt report`):** lee los `transcript.jsonl` reales y extrae `input_tokens`, `output_tokens`, `cache_read_tokens`, modelo por turno, clasificación fina de comandos, `salida_chars`, `exit_code` y truncados.
2. **CLI compacto (`gt`) y API HTTP JSON (`gt serve`):** permite a **Antigravity**, **OpenCode** o cualquier agente pedir solo los datos necesarios en JSON mínimo.

---

## Instalación rápida

```bash
pip install -e .
```

O ejecutarlo directamente sin instalar:

```bash
PYTHONPATH=src python -m guarda_tokens.cli --help
```

---

## Uso del comando `gt`

```bash
# 1. Mapa AST/regex de clases y funciones con lineas [inicio, fin]
gt symbols src/mi_modulo.py

# 2. Busqueda rapida con salida JSON compacta (limite por defecto: 25)
gt search src "patron_regex" --limit 20 --ext .py

# 3. Resumen compacto de un archivo de log
gt log datos/logs/app.log --lines 20

# 4. Verificacion silenciosa (py_compile + node --check + unittest)
gt verify --py src/a.py --js src/app.js --unittest-dir tests --unittest-pattern "test_*.py"

# 5. Consulta SELECT de solo lectura en SQLite
gt sql datos/mi_base.db "SELECT * FROM tabla LIMIT 5;"

# 6. Auditar sesiones locales y generar informe de fugas de tokens
gt audit --project "MiProyecto"
gt report

# 7. Iniciar API HTTP JSON local para Antigravity / OpenCode / scripts
gt serve --host 127.0.0.1 --port 8787
```

---

## Endpoints de la API local (`gt serve`)

| Método | Ruta | Función |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Estado y versión del servicio |
| `GET` | `/api/symbols?path=<archivo>` | Mapa compacto de símbolos y líneas |
| `GET` | `/api/search?dir=<ruta>&pattern=<regex>&limit=25` | Búsqueda compacta en JSON |
| `GET` | `/api/log?path=<log>&lines=25` | Resumen de errores/avisos y últimas líneas |
| `GET` | `/api/report?db_path=<db>&limit=12` | Informe de fugas de tokens desde SQLite |
| `POST` | `/api/verify` | Ejecuta `py_compile`, `node --check` y `unittest` |
| `POST` | `/api/audit` | Indexa `transcript.jsonl` en SQLite local |
| `POST` | `/api/sql` | Consulta `SELECT` de solo lectura |

---

## Privacidad y seguridad

- **100 % local:** ninguna base de datos, log ni transcript sale de tu máquina.
- `.gitignore` bloquea `datos/`, `*.db`, `*.log`, `*.jsonl`, `.env*`, `runtime/` y `compilaciones/`.

---

## Licencia

Doble licencia libre disyuntiva **`EUPL-1.2 OR AGPL-3.0-only`**. Consulta [`LICENSE`](LICENSE) y [`LICENSING.md`](LICENSING.md).
