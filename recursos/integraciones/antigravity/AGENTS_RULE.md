# Regla Obligatoria — Uso de Guarda Tokens (`gt`) en Antigravity

> Esta regla obliga al agente a sustituir operaciones deterministas por `gt` (1 peticion -> 1 JSON compacto) y a delegar Git/GitHub en `gtm`.

1. **Lectura inteligente (anti-relectura):**
   - Antes de leer un archivo grande o repetido, usa `gt symbols <archivo>` para localizar el rango exacto `[inicio, fin]`.
   - Usa `gt read <archivo> --start <L1> --end <L2> --etag <ETAG>` para evitar releer archivos sin cambios (`sin_cambios: true`).
2. **Arboles, busquedas, logs y SQLite:**
   - Listar archivos: `gt tree <dir> --depth 3 --limit 80` (no `Get-ChildItem`/`ls -R` masivo).
   - Buscar texto: `gt search <dir> <regex> --limit 20` (no `rg`/`Select-String` sin limite).
   - Revisar logs: `gt log <archivo> --lines 25`.
   - Consultar SQLite: `gt sql <bd> "SELECT ... LIMIT 20;"`.
3. **Verificacion y pruebas:**
   - Usa `gt verify --py ... --js ... --unittest-dir tests --unittest-pattern "test_*.py"` en vez de volcar trazas largas.
4. **JSON reparable:**
   - Si una entrada JSON puede venir mal formada, pasala por `gt format-json` o `POST /api/node`.
5. **Git y GitHub:**
   - Toda operacion Git/GitHub va a **`gtm`** (nunca duplicar ni exponer tokens). En `gt`: nodo `git.gtm`.
6. **Protocolo no bloqueante (cero polling):**
   - Si `POST /api/job` devuelve **`202 Accepted`** con `"accion_agente": "FINALIZAR_TURNO"` y `"polling_permitido": false`, **cierra tu turno inmediatamente**. Prohibido llamar `manage_task:status` o `sleep` en bucle.
   - Al recibir el nuevo prompt `[JOB <job_id> | correlacion: <etiqueta>]`, tratalo como resultado de esa tarea pendiente, no del ultimo prompt del usuario.
   - Para recoger avisos agrupados manualmente: `gt job-inbox --clean` (o `GET /api/jobs/inbox?clean=1`).
