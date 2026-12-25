# Regla de Uso — Guarda Tokens (`gt`) en Antigravity

> **Uso de `gt` para ahorro de tokens.** Esta **prohibido** sustituir `gt` por lecturas o busquedas masivas nativas cuando `gt` esta disponible. **`norma` y `gtm` son opcionales**: no es obligatorio tenerlos ni descargarlos automaticamente.

1. **Lectura y exploracion con `gt`:**
   - Antes de leer un archivo grande o repetido: `gt symbols <archivo>` para localizar el rango exacto `[inicio, fin]`.
   - Lectura con cache: `gt read <archivo> --start <L1> --end <L2> --etag <ETAG>` (`sin_cambios: true` evita releer).
   - Listar archivos: `gt tree <dir> --depth 3 --limit 80` (**prohibido** `Get-ChildItem`/`ls -R` masivo).
   - Buscar texto: `gt search <dir> <regex> --limit 20` (**prohibido** `rg`/`Select-String` sin limite).
   - Logs y SQLite: `gt log <archivo> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
   - Verificacion y pruebas: `gt verify --py ... --js ... --unittest-dir tests --unittest-pattern "test_*.py"` (en lugar de volcar trazas largas).
   - JSON reparable: `gt format-json` o `POST /api/node`.
2. **Gobernanza opcional con `norma`:**
   - Si `norma` esta instalado y disponible, usalo para `norma contexto` antes de modificar codigo o docs y `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad` antes de entregar.
   - Si no esta instalado o falla, continua sin bloquear ni descargarlo automaticamente.
3. **Git y GitHub opcional con `gtm`:**
   - Si `gtm` esta instalado y disponible, puedes delegar operaciones Git/GitHub en `gtm` (o en `gt` via nodo `git.gtm`).
   - Prohibido exponer tokens. Si `gtm` no esta instalado, usa las herramientas Git disponibles sin descargarlo automaticamente.
4. **Clausula de fallback (solo ante fallo real):**
   - Si `gt` devuelve un error no recuperable o no esta en `PATH`, indica en 1 linea el error exacto (sin secretos) y usa fallback nativo solo para esa operacion.
5. **Protocolo no bloqueante (cero polling):**
   - Si `POST /api/job` devuelve **`202 Accepted`** con `"accion_agente": "FINALIZAR_TURNO"` y `"polling_permitido": false`, **cierra tu turno inmediatamente**. Prohibido llamar `manage_task:status` o `sleep` en bucle.
   - Al recibir el nuevo prompt `[JOB <job_id> | correlacion: <etiqueta>]`, tratalo como resultado de esa tarea pendiente, no del ultimo prompt del usuario.
   - Para recoger avisos agrupados manualmente: `gt job-inbox --clean` (o `GET /api/jobs/inbox?clean=1`).
