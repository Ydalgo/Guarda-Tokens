# Regla Estricta y Obligatoria — Triada `gt` + `norma` + `gtm` en Antigravity

> **Uso obligatorio sin excepciones.** En cualquier proyecto esta **prohibido** sustituir `gt`, `norma` o `gtm` por comandos nativos o manuales equivalentes. El unico motivo valido para usar un fallback nativo es que **alguno de los 3 falle al ejecutarse o no este instalado** (solo para ese pilar; los otros dos siguen siendo obligatorios).

1. **Lectura y exploracion obligatoria con `gt`:**
   - Antes de leer un archivo grande o repetido: `gt symbols <archivo>` para localizar el rango exacto `[inicio, fin]`.
   - Lectura con cache: `gt read <archivo> --start <L1> --end <L2> --etag <ETAG>` (`sin_cambios: true` evita releer).
   - Listar archivos: `gt tree <dir> --depth 3 --limit 80` (**prohibido** `Get-ChildItem`/`ls -R` masivo).
   - Buscar texto: `gt search <dir> <regex> --limit 20` (**prohibido** `rg`/`Select-String` sin limite).
   - Logs y SQLite: `gt log <archivo> --lines 25` y `gt sql <bd> "SELECT ... LIMIT 20;"`.
   - Verificacion y pruebas: `gt verify --py ... --js ... --unittest-dir tests --unittest-pattern "test_*.py"` (en lugar de volcar trazas largas).
   - JSON reparable: `gt format-json` o `POST /api/node`.
2. **Gobernanza y auditoria obligatoria con `norma`:**
   - **Antes de modificar codigo o docs:** ejecutar `norma contexto` y respetar `normas_relevantes`, `decisiones` y `nivel_sugerido`.
   - **Antes de entregar cambios:** ejecutar `norma verificar`, `norma auditar documentacion` y `norma auditar seguridad` (o la bateria de entrega correspondiente).
   - **Prohibido** omitir o debilitar controles de `norma`, ocultar fallos o declarar verificaciones no ejecutadas.
3. **Git y GitHub obligatorio con `gtm`:**
   - **Toda** operacion Git o GitHub (`status`, `diff`, `commit`, `push`, `pull`, PR, issues, releases, etc.) debe delegarse en **`gtm`** (o en `gt` via nodo `git.gtm`).
   - **Prohibido** invocar `git`/`gh` autenticado por cuenta propia, duplicar logica o exponer tokens.
4. **Clausula unica de excepcion (solo ante fallo real):**
   - Solo si `gt`, `norma` o `gtm` devuelve error no recuperable o no esta en `PATH`:
     1. Indicar en 1 linea que pilar fallo y el error exacto (sin secretos).
     2. Si falta en `PATH`, ejecutar `gt doctor` o `gt update --install-missing` una vez antes de rendirse.
     3. Usar fallback nativo **unicamente** para la operacion del pilar caido, manteniendo obligatorios los otros dos.
5. **Protocolo no bloqueante (cero polling):**
   - Si `POST /api/job` devuelve **`202 Accepted`** con `"accion_agente": "FINALIZAR_TURNO"` y `"polling_permitido": false`, **cierra tu turno inmediatamente**. Prohibido llamar `manage_task:status` o `sleep` en bucle.
   - Al recibir el nuevo prompt `[JOB <job_id> | correlacion: <etiqueta>]`, tratalo como resultado de esa tarea pendiente, no del ultimo prompt del usuario.
   - Para recoger avisos agrupados manualmente: `gt job-inbox --clean` (o `GET /api/jobs/inbox?clean=1`).
