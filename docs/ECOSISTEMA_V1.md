# Especificacion del Contrato Comun del Ecosistema (`ECOSISTEMA_V1`)

> **Version:** `1.0`
> **Fecha:** `2026-12-25`
> **Estado:** Vigente en `gt` (`1.2.0`); lista para replicar en `gtm`, `norma` y futuras aplicaciones del ecosistema.
> **Principio Rector:** Todas las herramientas pilar comparten los mismos flags globales, comandos base, envelope JSON, codigos de salida, registro de repositorios, autoactualizacion desde GitHub, instalacion de pilares faltantes e integracion no destructiva en agentes locales.

---

## 1. Arquitectura y pilares actuales

| Tool | Ejecutable | Responsabilidad unica | Repositorio GitHub canonico | Variable de override |
| :--- | :--- | :--- | :--- | :--- |
| **`gt`** | `gt` | Ahorro de tokens, auditoria SQLite de transcripts, cache ETag, reparacion JSON, jobs no bloqueantes | `https://github.com/Ydalgo/Guarda-Tokens.git` | `GT_REPO_GT` |
| **`gtm`** | `gtm` | Autenticacion GitHub, tokens temporales, Git/GitHub seguro, copias y broker | `https://github.com/Ydalgo/GitHub-Token-Manager.git` | `GT_REPO_GTM` |
| **`norma`** | `norma` | Gobernanza documental, estado, verificacion, auditoria de calidad/seguridad y roadmap | `https://github.com/Ydalgo/Norma.git` | `GT_REPO_NORMA` |

> **Regla de delegacion:** Ninguna herramienta duplica la logica de otra. Si `gt` necesita GitHub delega en `gtm` (`git.gtm`); si necesita gobernanza delega en `norma` (`norma.run`). Las futuras herramientas deben seguir el mismo patron.

```mermaid
flowchart LR
    A["Agente / Script / Usuario"] --> GT["gt (gt/v1)"]
    A --> GTM["gtm (gtm/v1)"]
    A --> NORMA["norma (norma/v1)"]
    GT -. "git.gtm" .-> GTM
    GT -. "norma.run" .-> NORMA
    GT -. "update --install-missing" .-> GTM
    GT -. "update --install-missing" .-> NORMA
```

---

## 2. Flags globales obligatorios (antes del subcomando)

Toda herramienta del ecosistema debe aceptar estos flags **antes** del subcomando:

| Flag | Comportamiento obligatorio |
| :--- | :--- |
| `-V`, `--version` | Muestra `<tool> <version>` en una linea y sale con codigo `0`. |
| `--compact` | Serializa la salida JSON en **1 sola linea** (`separators=(",", ":")`) para ahorro maximo de tokens. |
| `--envelope` | Envuelve la salida en el contrato comun `<tool>/v1` (seccion 4). |

*Recomendacion de compatibilidad:* Si una herramienta ya tiene salida plana estable (como `gt`), mantenerla por defecto y activar el envelope con `--envelope`. Las herramientas nuevas deben usar el envelope por defecto.

---

## 3. Subcomandos comunes obligatorios

| Subcomando | Funcion | Flags minimos |
| :--- | :--- | :--- |
| `<tool> version` | Devuelve version, Python, plataforma y disponibilidad de los otros pilares en `PATH`. | — |
| `<tool> doctor` | Diagnostica entorno local (Python >= `3.10`, permisos de escritura en `data_dir`, rutas de BD, existencia de pilares hermanos y `recomendaciones` accionables). | — |
| `<tool> update` | Comprueba o ejecuta actualizacion desde GitHub, instalacion de pilares faltantes e integracion automatica en agentes detectados. | `--check`, `--no-pull`, `--no-integrations`, `--install-missing`, `--sync-ecosystem`, `--tools-dir` |

### 3.1 Comportamiento de `update`

1. **`--check` (solo lectura):** nunca modifica repositorios, paquetes ni archivos de agentes.
   - Si `<repo>/.git` existe: ejecuta `git fetch --quiet` y `git rev-list --count HEAD..@{u}` para informar `behind_commits` y `update_available`.
   - Para cada pilar hermano: informa `instalada` (`bool`), `ruta_bin`, `repo_url` y `estado` (`instalada`, `actualizable` o `no_instalada`).
   - Para cada agente local: informa `detectado`, `instalado` y `al_dia`.
2. **Modo normal (`<tool> update`):**
   - Ejecuta `git pull --ff-only` sobre el propio repositorio (salvo `--no-pull`).
   - Sincroniza de forma **no destructiva e idempotente** las reglas del tool en los agentes locales detectados (salvo `--no-integrations`).
3. **`--install-missing`:**
   - Para cada pilar del registro que **no** este en `PATH`:
     1. Clona `repo_url` dentro de `<tools_dir>/<dir_nombre>` (por defecto `GT_TOOLS_DIR` o `~/.local/share/ydalgo-tools`).
     2. Ejecuta `python -m pip install -e <destino>`.
     3. Verifica que el ejecutable queda disponible con `shutil.which`.
4. **`--sync-ecosystem`:**
   - Si `<tools_dir>/<dir_nombre>/.git` existe para un pilar ya instalado, ejecuta `git pull --ff-only` sobre el.

### 3.2 Integracion automatica en agentes locales (no destructiva)

Solo se escribe si la carpeta base del agente existe en el sistema. **Nunca** se sobrescriben archivos principales del usuario (`AGENTS.md`, `CLAUDE.md`).

| Agente | Formato | Carpeta base detectada | Archivos gestionados |
| :--- | :--- | :--- | :--- |
| `antigravity` | `antigravity-plugin` | `~/.gemini` | `~/.gemini/config/plugins/<tool-slug>/plugin.json`, `skills/<tool-slug>/SKILL.md` y `rules/AGENTS.md` |
| `opencode` | `skill-md` | `~/.config/opencode` | `~/.config/opencode/skills/<tool-slug>/SKILL.md` |
| `codex` | `skill-md` | `~/.codex` | `~/.codex/skills/<tool-slug>/SKILL.md` |
| `claude_code` | `skill-md` | `~/.claude` | `~/.claude/skills/<tool-slug>/SKILL.md` |

> **Robustez en entornos restringidos (sandbox):** Toda comprobacion `is_dir()` / `is_file()` sobre rutas bajo `Path.home()` debe capturar `OSError` / `PermissionError` y devolver `False` sin lanzar excepcion.

---

## 4. Contrato JSON unificado (`<tool>/v1`)

### 4.1 Respuesta exitosa (`ok: true`)

```json
{
  "schema": "<tool>/v1",
  "ok": true,
  "tool": "<tool>",
  "version": "1.2.0",
  "command": "<subcomando>",
  "data": { }
}
```

### 4.2 Respuesta de error (`ok: false`)

```json
{
  "schema": "<tool>/v1",
  "ok": false,
  "tool": "<tool>",
  "version": "1.2.0",
  "command": "<subcomando>",
  "error": {
    "code": "CODIGO_ESTABLE",
    "message": "Descripcion breve del error sin secretos.",
    "sugerencia": "Comando o accion recomendada para recuperarse."
  },
  "data": { }
}
```

### 4.3 Reglas estrictas de salida

1. **Un solo documento JSON valido por invocacion en `stdout`:** nunca imprimir logs, progreso ni avisos de migracion en `stdout` antes del JSON (enviarlos a `stderr` o suprimirlos).
2. **UTF-8 obligatorio en Windows:** al iniciar `main()`, reconfigurar `sys.stdout` y `sys.stderr` con `reconfigure(encoding="utf-8", errors="replace")` para evitar `UnicodeEncodeError` en consolas `cp1252`.
3. **Sin doble serializacion:** los campos estructurados (`data`, `evidencia`) deben ser objetos/arrays JSON reales, no strings JSON escapados.
4. **Sin secretos en errores:** mensajes, `sugerencia` y `data` nunca deben exponer tokens, claves `.pem` ni credenciales.

---

## 5. Codigos de salida estandar

| Codigo | Significado | Uso |
| :---: | :--- | :--- |
| `0` | Exito | Operacion completada (`ok: true`) |
| `1` | Error general / configuracion / uso | Argumentos invalidos, fallo de validacion o error no tipado |
| `2` | Fallo de autenticacion | Credenciales rechazadas (`gtm`) |
| `3` | Fallo de red / timeout | Sin conectividad o `timeout_s` vencido |
| `4` | Permisos insuficientes | Access denied / rate limit / permisos de disco |
| `5` | Integridad comprometida | Hash SHA-256 o auditoria invalida |
| `6` | Token invalido | Sesion o token revocado/expirado |
| `7` | Error interno | Excepcion inesperada |
| `8` | Cancelado | Interrupcion del usuario |

*(Herramientas simples como `gt` y `norma` pueden usar solo `0` y `1` en una primera fase, reservando `2..8` para futuras alineaciones.)*

---

## 6. Variables de entorno compartidas

| Variable | Proposito | Valor por defecto |
| :--- | :--- | :--- |
| `GT_TOOLS_DIR` | Carpeta base donde clonar e instalar herramientas pilar faltantes | `~/.local/share/ydalgo-tools` |
| `GT_REPO_GT` | Override de URL GitHub de `gt` | `https://github.com/Ydalgo/Guarda-Tokens.git` |
| `GT_REPO_GTM` | Override de URL GitHub de `gtm` | `https://github.com/Ydalgo/GitHub-Token-Manager.git` |
| `GT_REPO_NORMA` | Override de URL GitHub de `norma` | `https://github.com/Ydalgo/Norma.git` |
| `<TOOL>_DATA_DIR` | Directorio local de datos (SQLite, logs, cache) | `datos/` o ruta OS del tool |

---

## 7. Checklist de adopcion para `gtm`, `norma` y futuras apps

### 7.1 Tareas concretas para `gtm` (`0.2.0` -> `0.3.0`)
- [ ] Anadir flag global `--compact` en `presentation/cli.py` (`_emit_json` sin indentacion).
- [ ] Anadir campo opcional `sugerencia` en `_emit_error` (`gtm/v1`).
- [ ] Ampliar `gtm doctor` para informar disponibilidad de `gt` y `norma` en `PATH`.
- [ ] Ampliar `infrastructure/updater.py` con `--install-missing`, `--sync-ecosystem` y `--tools-dir` usando el registro comun de la seccion 1 (`gt`, `norma`).
- [ ] Documentar si los errores JSON permanecen en `stderr` o anadir `--errors-to-stdout` para paridad con `gt` y `norma`.
- [ ] Reconfigurar `stdout`/`stderr` a UTF-8 al inicio de `main()`.

### 7.2 Tareas concretas para `norma` (`0.1.0` -> `0.2.0`)
- [ ] Reconfigurar `stdout`/`stderr` a UTF-8 al inicio de `main()`.
- [ ] Enviar avisos de migracion (`Aplicando migracion N...`) a `stderr` para no corromper el JSON de `stdout` (especialmente en `norma estado`).
- [ ] Anadir flags globales `-V`/`--version`, `--compact` (por defecto en `vibecoding`) y `--pretty` / `--envelope`.
- [ ] Anadir subcomando `norma version` (con disponibilidad de `gt` y `gtm`).
- [ ] Anadir subcomando `norma doctor` (Python, `.norma/`, estado de migraciones SQLite, `git`, `gt` y `gtm`).
- [ ] Incluir `schema: "norma/v1"` y `ok: bool` en `core/output.py` y devolver `evidencia` como objeto JSON real (sin doble serializacion).
- [ ] Implementar `norma update` (`--check`, `--no-pull`, `--no-integrations`, `--install-missing`, `--sync-ecosystem`, `--tools-dir`) replicando `src/guarda_tokens/actualizador.py`.
- [ ] Delegar operaciones de tokens/Git en `gt` y `gtm` cuando esten disponibles en `PATH`.

### 7.3 Checklist para cualquier nueva herramienta pilar
- [ ] Reutilizar `configuracion.py` (`<TOOL>_DATA_DIR`), `dependencias.py` y `actualizador.py` (patron de `gt`).
- [ ] Soportar `-V`/`--version`, `--compact`, `--envelope`, `version`, `doctor` y `update`.
- [ ] Emitir siempre `<tool>/v1` valido en `stdout` con UTF-8 seguro en Windows.
- [ ] Anadir su entrada en `REPOS_ECOSISTEMA` de los demas pilares.
- [ ] Incluir pruebas unitarias aisladas (sin red real) de `version`, `doctor`, `update --check`, `--install-missing` mockeado y sincronizacion idempotente de integraciones.

---

## 8. Implementacion de referencia en `gt` (`1.2.0`)

Los archivos de referencia probados en este repositorio (19/19 pruebas OK) son:
- [`src/guarda_tokens/ecosistema.py`](../src/guarda_tokens/ecosistema.py) — Envelope `gt/v1`, `obtener_version_info()` y `diagnosticar_ecosistema()`.
- [`src/guarda_tokens/actualizador.py`](../src/guarda_tokens/actualizador.py) — Registro `REPOS_ECOSISTEMA`, `sincronizar_integraciones()`, `gestion_pilar()` y `ejecutar_actualizacion()`.
- [`src/guarda_tokens/dependencias.py`](../src/guarda_tokens/dependencias.py) — Registro canonico de modulos internos y herramientas opcionales (`gtm`, `norma`, `node`).
- [`src/guarda_tokens/cli.py`](../src/guarda_tokens/cli.py) — UTF-8, flags globales (`-V`, `--compact`, `--envelope`) y subcomandos (`version`, `doctor`, `update`).
- [`src/guarda_tokens/arbol_motor.py`](../src/guarda_tokens/arbol_motor.py) — Helper `_delegar_cli()` y nodos `git.gtm`, `norma.run`, `eco.doctor`, `eco.update`.
- [`src/guarda_tokens/api.py`](../src/guarda_tokens/api.py) — Endpoints `GET /api/doctor` y `POST /api/update`.
- [`docs/DECISIONES/ADR-002-contrato-unificado-ecosistema.md`](DECISIONES/ADR-002-contrato-unificado-ecosistema.md) — Decision de arquitectura completa.
