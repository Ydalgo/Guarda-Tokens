# Reglas Especificas del Repositorio — Guarda Tokens

> Sigue los estandares globales **Estandar Documentacion** y **Estandar Proyectos** (`docs/` en espanol MAYUSCULAS + nombres ASCII puros, codigo en `src/`, pruebas en `tests/`).

- **Cero dependencias externas obligatorias:** usar biblioteca estandar de Python 3.10+.
- **Privacidad estricta:** nunca subir bases de datos locales (`*.db`), logs (`*.log`), transcripts (`*.jsonl`) ni credenciales al repositorio.
- **Pruebas:** ejecutar `PYTHONPATH=src python -m unittest discover -s tests -p "test_*.py" -v` tras cualquier cambio tecnico.
- **Documentacion:** actualizar [`docs/HISTORIAL/CHANGELOG.md`](docs/HISTORIAL/CHANGELOG.md) y fichas afectadas ante cambios funcionales o de arquitectura.
