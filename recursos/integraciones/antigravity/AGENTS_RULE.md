# Regla de Uso — Guarda Tokens (`gt`) en Antigravity

> **Uso de `gt` para ahorro de tokens.** Esta **prohibido** sustituir `gt` por lecturas o busquedas masivas nativas cuando `gt` esta disponible. **`norma` y `gtm` son opcionales**: no es obligatorio tenerlos ni descargarlos automaticamente.

1. **Lectura y exploracion con `gt`:**
   - Antes de leer un archivo grande o repetido: `gt symbols <archivo>` para localizar el rango exacto `[inicio, fin]`.
   - Lectura con cache: `gt read <archivo> --start <L1> --end <L2> --etag <ETAG>` (`sin_cambios: true` evita releer).
   - Listar archivos: `gt tree <dir> --depth 3 --limit 80` (**prohibido** `Get-ChildItem`/`ls -R` masivo).
   - Buscar texto: `gt search <dir> "<regex>" --limit 20` (**prohibido** `rg`/`Select-String` sin limite; en PowerShell entrecomillar siempre regex con `|`).
   - Logs y SQLite: `gt log <archivo> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
   - Verificacion y pruebas: `gt verify --py ... --js ... --unittest-dir tests --unittest-pattern "test_*.py"` (autodetecta `src/` en `PYTHONPATH`; admite `--pythonpath <dir>`).
   - JSON reparable: `gt format-json` o `POST /api/node`.
2. **Otras herramientas del ecosistema (opcionales):**
   - `norma` y `gtm` son independientes y opcionales: no es obligatorio tenerlos ni descargarlos automaticamente. Si estan instalados, sigue las reglas propias de cada uno (sin duplicar sus comandos ni instrucciones aqui).
3. **Clausula de fallback (solo ante fallo real):**
   - Si `gt` devuelve un error no recuperable o no esta en `PATH`, indica en 1 linea el error exacto (sin secretos) y usa fallback nativo solo para esa operacion.
4. **Protocolo no bloqueante (cero polling):**
   - Si `POST /api/job` devuelve **`202 Accepted`** con `"accion_agente": "FINALIZAR_TURNO"` y `"polling_permitido": false`, **cierra tu turno inmediatamente**. Prohibido llamar `manage_task:status` o `sleep` en bucle.
   - Al recibir el nuevo prompt `[JOB <job_id> | correlacion: <etiqueta>]`, tratalo como resultado de esa tarea pendiente, no del ultimo prompt del usuario.
   - Para recoger avisos agrupados manualmente: `gt job-inbox --clean` (o `GET /api/jobs/inbox?clean=1`).
