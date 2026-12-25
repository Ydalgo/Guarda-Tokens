# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Formateador y reparador determinista de JSON para entradas de modelos LLM.

Corrige fallos frecuentes sin consumir tokens del modelo:
- Bloques markdown ```` ```json ... ``` ```` y texto envolvente.
- Comentarios de linea (`//` o `#`).
- Comas colgantes (`,}` o `,]`).
- Literales Python (`True`, `False`, `None`) y comillas simples (via `ast.literal_eval`).

Devuelve siempre un sobre compacto con `ok`, `reparado`, `cambios` y `data`.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any, Optional

_RE_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", flags=re.DOTALL | re.IGNORECASE)
_RE_COMA_COLGANTE = re.compile(r",\s*([}\]])")
_RE_COMENTARIO_LINEA = re.compile(r"^\s*(?://|#).*$")


def _extraer_bloque_json(texto: str) -> tuple[str, list[str]]:
    cambios: list[str] = []
    s = texto.strip()
    m_fence = _RE_FENCE.search(s)
    if m_fence:
        s = m_fence.group(1).strip()
        cambios.append("fence_md")

    # Si hay texto alrededor de un objeto/array JSON, recortar al bloque exterior.
    if s and s[0] not in "{[":
        ini_obj = s.find("{")
        ini_arr = s.find("[")
        candidatos = [i for i in (ini_obj, ini_arr) if i != -1]
        if candidatos:
            ini = min(candidatos)
            cierre = "}" if s[ini] == "{" else "]"
            fin = s.rfind(cierre)
            if fin > ini:
                s = s[ini : fin + 1]
                cambios.append("texto_envolvente")
    return s, cambios


def _limpiar_comentarios_linea(texto: str) -> tuple[str, bool]:
    lineas = texto.splitlines()
    filtradas = [ln for ln in lineas if not _RE_COMENTARIO_LINEA.match(ln)]
    if len(filtradas) != len(lineas):
        return "\n".join(filtradas), True
    return texto, False


def reparar_json(entrada: Any) -> dict[str, Any]:
    """Convierte o repara `entrada` en JSON valido y devuelve un sobre compacto."""
    if isinstance(entrada, (dict, list)):
        return {"ok": True, "reparado": False, "cambios": [], "data": entrada}

    if entrada is None:
        return {"ok": True, "reparado": True, "cambios": ["none_a_objeto"], "data": {}}

    raw = str(entrada)
    if not raw.strip():
        return {"ok": True, "reparado": True, "cambios": ["vacio_a_objeto"], "data": {}}

    # Intento directo (camino rapido, 0 reparaciones)
    try:
        return {"ok": True, "reparado": False, "cambios": [], "data": json.loads(raw)}
    except json.JSONDecodeError:
        pass

    s, cambios = _extraer_bloque_json(raw)

    s_sin_com, hubo_com = _limpiar_comentarios_linea(s)
    if hubo_com:
        s = s_sin_com
        cambios.append("comentarios_linea")

    s_sin_coma = _RE_COMA_COLGANTE.sub(r"\1", s)
    if s_sin_coma != s:
        s = s_sin_coma
        cambios.append("coma_colgante")

    try:
        return {"ok": True, "reparado": True, "cambios": cambios or ["normalizado"], "data": json.loads(s)}
    except json.JSONDecodeError:
        pass

    # Fallback controlado para comillas simples y True/False/None estilo Python
    try:
        obj = ast.literal_eval(s)
        if isinstance(obj, (dict, list, str, int, float, bool)) or obj is None:
            cambios.append("literal_python")
            return {"ok": True, "reparado": True, "cambios": cambios, "data": obj}
    except (SyntaxError, ValueError):
        pass

    return {
        "ok": False,
        "error": "JSON invalido e irrecuperable",
        "sugerencia": 'Envia un objeto JSON valido, p. ej. {"path": "archivo.py"}',
    }


def validar_esquema(
    data: Any,
    requeridos: tuple[str, ...] = (),
    defaults: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Valida que `data` sea un objeto con las claves `requeridos` y aplica `defaults`."""
    if not isinstance(data, dict):
        return {
            "ok": False,
            "error": "Se esperaba un objeto JSON (dict).",
            "sugerencia": f"Claves requeridas: {list(requeridos)}",
        }
    out = dict(defaults or {})
    out.update(data)
    faltantes = [k for k in requeridos if k not in out or out[k] in (None, "")]
    if faltantes:
        return {
            "ok": False,
            "error": f"Faltan campos requeridos: {', '.join(faltantes)}",
            "sugerencia": "Ejemplo: {" + ", ".join(f'"{k}": "..."' for k in requeridos) + "}",
        }
    return {"ok": True, "data": out}
