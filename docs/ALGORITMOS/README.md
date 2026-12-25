# Algoritmos — Guarda Tokens

Indice de algoritmos, heuristicas y reglas de clasificacion/sanitizacion.

- Clasificacion fina de comandos (`auditor.py:clasificar_comando`).
- Sanitizacion y anonimizacion con hashes SHA-256 locales (`auditor.py:_hash_corto`, `_sanitizar_categoria_privada`).
- Deduplicacion idempotente por huella de archivo y registro (`almacen_crudo.py:ingestar_archivo`, `_insertar_evento`).
