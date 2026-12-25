# Criptografia y Preparacion Postcuantica (PQC) — Guarda Tokens (`gt`)

## Inventario criptografico actual
`gt` **no** implementa cifrado asimetrico, intercambio de claves, firmas digitales ni terminacion TLS propia.

| Uso | Algoritmo | Proposito | Riesgo cuantico |
| :--- | :--- | :--- | :--- |
| ETags de `fs.read` | `SHA-256` (truncado a 16 hex) | Detectar cambios locales en archivos | Bajo (no confidencialidad) |
| Deduplicacion en `almacen_crudo.py` | `SHA-256` | Idempotencia de ingesta | Bajo |
| Anonimizacion `--privacy-strict` | `SHA-256` con sal local | Pseudonimizacion local (`conv#`, `arch#`, `obj#`) | Bajo |
| IDs de jobs | `secrets.token_hex(4)` | Correlacion local de tareas (`j-xxxxxxxx`) | Nulo |

## Plan de migracion postcuantica
- **Estado:** `inventario: true`, `postcuantica: no aplica actualmente` (sin criptografia de clave publica ni canales cifrados propios).
- **Criterio futuro:** si en el futuro se anade firma de paquetes/artefactos, transporte TLS remoto o cifrado de backups, se evaluaran algoritmos estandarizados NIST PQC (ML-KEM / ML-DSA) o bibliotecas delegadas mantenidas, evitando implementar criptografia propia.
