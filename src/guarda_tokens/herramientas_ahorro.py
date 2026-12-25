# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Micro-herramientas JSON compactas para ahorrar tokens en Antigravity, OpenCode, etc."""

from __future__ import annotations

import ast
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from guarda_tokens.configuracion import DIR_EXCLUIR as IGNORAR_DIRS, abrir_sqlite_ro


def mapa_simbolos(ruta: str | Path) -> dict[str, Any]:
    """Devuelve indice compacto de clases/funciones y sus lineas (`[inicio, fin]`)."""
    p = Path(ruta)
    if not p.is_file():
        return {"ok": False, "error": f"No existe el archivo: {p}"}
    suf = p.suffix.lower()
    if suf == ".py":
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:
            return {"ok": False, "error": f"Error de sintaxis en linea {exc.lineno}: {exc.msg}"}
        simbolos = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                simbolos.append({
                    "tipo": "class" if isinstance(node, ast.ClassDef) else "def",
                    "nombre": node.name,
                    "inicio": int(node.lineno),
                    "fin": int(getattr(node, "end_lineno", node.lineno)),
                })
        simbolos.sort(key=lambda x: x["inicio"])
        return {"ok": True, "archivo": str(p), "total": len(simbolos), "simbolos": simbolos}

    if suf in (".js", ".mjs", ".ts", ".jsx", ".tsx"):
        lineas = p.read_text(encoding="utf-8", errors="replace").splitlines()
        patron = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class)\s+([a-zA-Z0-9_$]+)")
        simbolos = []
        for idx, linea in enumerate(lineas, start=1):
            m = patron.match(linea)
            if m:
                simbolos.append({"tipo": "sym", "nombre": m.group(1), "inicio": idx})
        return {"ok": True, "archivo": str(p), "total": len(simbolos), "simbolos": simbolos}

    return {"ok": False, "error": f"Extension no soportada aun para mapa de simbolos: {suf}"}


def buscar_json(
    directorio: str | Path,
    patron: str,
    limite: int = 25,
    extensiones: Optional[list[str]] = None,
    ignorar_mayusculas: bool = True,
    agrupado: bool = False,
    metricas: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Buscador rapido tipo ripgrep en Python puro con salida JSON compacta."""
    raiz = Path(directorio)
    if not raiz.exists():
        return {"ok": False, "error": f"No existe la ruta: {raiz}"}
    flags = re.IGNORECASE if ignorar_mayusculas else 0
    try:
        rx = re.compile(patron, flags)
    except re.error as exc:
        return {"ok": False, "error": f"Regex invalida: {exc}"}
    exts = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in (extensiones or [])}

    hits: list[dict[str, Any]] = []
    por_archivo: dict[str, list[list[Any]]] = {}
    bytes_brutos = 0
    archivos = [raiz] if raiz.is_file() else sorted(raiz.rglob("*"))
    truncado = False
    for f in archivos:
        if any(part in IGNORAR_DIRS for part in f.parts) or not f.is_file():
            continue
        if exts and f.suffix.lower() not in exts:
            continue
        try:
            if f.stat().st_size > 2 * 1024 * 1024:
                continue
            texto = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for idx, linea in enumerate(texto.splitlines(), start=1):
            if rx.search(linea):
                rel = str(f.relative_to(raiz)) if raiz.is_dir() else f.name
                bytes_brutos += len(f"{rel}:{idx}:{linea}\n".encode("utf-8", errors="replace"))
                recortada = linea.strip()[:160]
                if agrupado:
                    por_archivo.setdefault(rel, []).append([idx, recortada])
                hits.append({"archivo": rel, "linea": idx, "texto": recortada})
                if len(hits) >= max(1, int(limite)):
                    truncado = True
                    break
        if truncado:
            break

    if metricas is not None:
        metricas["bytes_baseline"] = bytes_brutos
        metricas["tipo_medicion"] = "real" if bytes_brutos > 0 else "solo_salida"

    if agrupado:
        return {"ok": True, "total": len(hits), "truncado": truncado, "por_archivo": por_archivo}
    return {"ok": True, "total": len(hits), "truncado": truncado, "hits": hits}


def resumen_log(ruta_log: str | Path, lineas: int = 25) -> dict[str, Any]:
    """Devuelve las ultimas N lineas y un conteo rapido de errores/avisos."""
    p = Path(ruta_log)
    if not p.is_file():
        return {"ok": False, "error": f"No existe el log: {p}"}
    todas = p.read_text(encoding="utf-8", errors="replace").splitlines()
    n_err = sum(1 for l in todas if "ERROR" in l or "Traceback" in l or "Exception" in l)
    n_warn = sum(1 for l in todas if "WARNING" in l or "AVISO" in l)
    cola = todas[-max(1, int(lineas)):]
    return {
        "ok": True,
        "archivo": str(p),
        "lineas_totales": len(todas),
        "errores": n_err,
        "avisos": n_warn,
        "cola": [l[:220] for l in cola],
    }


def verificar_rapido(
    archivos_py: Optional[list[str]] = None,
    archivos_js: Optional[list[str]] = None,
    unittest_dir: Optional[str] = None,
    unittest_pattern: Optional[str] = None,
    python_bin: Optional[str] = None,
    pythonpath: Optional[list[str]] = None,
    metricas: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Ejecuta `py_compile`, `node --check` y `unittest` devolviendo un JSON compacto."""
    py = python_bin or sys.executable
    fallos: list[dict[str, str]] = []
    resumen_pasos: list[str] = []
    bytes_brutos = 0

    if archivos_py:
        r = subprocess.run([py, "-m", "py_compile", *archivos_py], capture_output=True, text=True)
        bytes_brutos += len(((r.stderr or "") + (r.stdout or "")).encode("utf-8", errors="replace"))
        if r.returncode != 0:
            fallos.append({"paso": "py_compile", "detalle": (r.stderr or r.stdout).strip()[:400]})
        else:
            resumen_pasos.append(f"py_compile:{len(archivos_py)} OK")

    for js in (archivos_js or []):
        r = subprocess.run(["node", "--check", js], capture_output=True, text=True)
        bytes_brutos += len(((r.stderr or "") + (r.stdout or "")).encode("utf-8", errors="replace"))
        if r.returncode != 0:
            fallos.append({"paso": f"node:{js}", "detalle": (r.stderr or r.stdout).strip()[:400]})
        else:
            resumen_pasos.append(f"node:{Path(js).name} OK")

    if unittest_dir and unittest_pattern:
        env = os.environ.copy()
        extra_paths: list[str] = []
        for ruta_pp in (pythonpath or []):
            if ruta_pp:
                extra_paths.append(str(Path(ruta_pp).resolve()))
        candidatos_src = [Path.cwd() / "src", Path(unittest_dir).resolve().parent / "src"]
        for cand in candidatos_src:
            if cand.is_dir():
                extra_paths.append(str(cand.resolve()))
        if extra_paths:
            actual = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
            combinado: list[str] = []
            for p in [*extra_paths, *actual]:
                if p not in combinado:
                    combinado.append(p)
            env["PYTHONPATH"] = os.pathsep.join(combinado)

        r = subprocess.run(
            [py, "-m", "unittest", "discover", "-s", unittest_dir, "-p", unittest_pattern],
            capture_output=True,
            text=True,
            env=env,
        )
        salida = (r.stderr or "") + "\n" + (r.stdout or "")
        bytes_brutos += len(salida.encode("utf-8", errors="replace"))
        m_ran = re.search(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+s)", salida)
        if r.returncode != 0:
            fallos.append({"paso": f"unittest:{unittest_pattern}", "detalle": salida.strip()[-600:]})
        else:
            etiq = f"{m_ran.group(1)} OK ({m_ran.group(2)})" if m_ran else "OK"
            resumen_pasos.append(f"unittest:{etiq}")

    if metricas is not None:
        metricas["bytes_baseline"] = bytes_brutos
        metricas["tipo_medicion"] = "real" if bytes_brutos > 0 else "solo_salida"

    return {"ok": len(fallos) == 0, "resumen": " | ".join(resumen_pasos), "fallos": fallos}


def consulta_sqlite_compacta(ruta_db: str | Path, query: str, limite: int = 20) -> dict[str, Any]:
    """Ejecuta una consulta SELECT de solo lectura y devuelve filas JSON compactas."""
    q = (query or "").strip()
    if not q.lower().startswith("select"):
        return {"ok": False, "error": "Solo se permiten consultas SELECT de solo lectura."}
    p = Path(ruta_db)
    if not p.is_file():
        return {"ok": False, "error": f"No existe la BD: {p}"}
    conn = abrir_sqlite_ro(p)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(q).fetchmany(max(1, int(limite)))
        return {"ok": True, "total": len(rows), "filas": [dict(r) for r in rows]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()
