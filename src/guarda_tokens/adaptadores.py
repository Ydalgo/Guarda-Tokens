# SPDX-FileCopyrightText: Guarda Tokens Contributors
# SPDX-License-Identifier: EUPL-1.2 OR AGPL-3.0-only

"""Interfaz de adaptadores multi-agente para normalizar transcripts locales.

Separa el formato especifico de cada agente (Antigravity, OpenCode, Claude Code)
del motor de auditoria SQLite y de las politicas de privacidad de `auditor.py`.
"""

from __future__ import annotations

import json
import re
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from guarda_tokens.configuracion import (
    RUTA_BRAIN_ANTIGRAVITY,
    RUTA_CLAUDE_DEFECTO,
    RUTA_OPENCODE_DEFECTO,
    abrir_sqlite_ro,
)


def _extraer_prompt_usuario(texto: str) -> str:
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", texto, flags=re.DOTALL)
    return m.group(1).strip() if m else texto.strip()


@dataclass
class LlamadaHerramienta:
    """Representacion normalizada de una llamada a herramienta emitida por un agente."""

    nombre: str
    argumentos: dict[str, Any] = field(default_factory=dict)
    args_chars: int = 0


@dataclass
class EventoNormalizado:
    """Evento comun independiente del agente de origen.

    Tipos soportados:
    - `turno`: entrada de usuario o wakeup del sistema.
    - `respuesta`: paso del planificador/modelo con uso de tokens y llamadas a herramientas.
    - `resultado`: salida de herramienta con tamano, exit_code y marca de truncado.
    """

    tipo: str
    timestamp: str = ""
    modelo: str = ""
    tipo_origen_turno: str = "usuario"
    prompt_texto: str = ""
    prompt_chars: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    tool_calls: list[LlamadaHerramienta] = field(default_factory=list)
    salida_chars: int = 0
    exit_code: Optional[int] = None
    truncado: int = 0


@dataclass
class SesionNormalizada:
    """Sesion completa devuelta por un adaptador."""

    conversation_id: str
    origen: str
    eventos: list[EventoNormalizado] = field(default_factory=list)


class AdaptadorTranscript(ABC):
    """Contrato base para adaptadores de transcripts de agentes de programacion."""

    nombre: str = "base"
    implementado: bool = False
    ruta_defecto: Optional[Path] = None

    @abstractmethod
    def iterar_sesiones(
        self,
        ruta_base: Optional[Path] = None,
        filtro_proyecto: Optional[str] = None,
    ) -> Iterator[SesionNormalizada]:
        """Itera sesiones normalizadas desde `ruta_base` o la ubicacion por defecto."""


class AdaptadorAntigravity(AdaptadorTranscript):
    """Adaptador real para `transcript.jsonl` de Antigravity."""

    nombre = "antigravity"
    implementado = True
    ruta_defecto = RUTA_BRAIN_ANTIGRAVITY

    def iterar_sesiones(
        self,
        ruta_base: Optional[Path] = None,
        filtro_proyecto: Optional[str] = None,
    ) -> Iterator[SesionNormalizada]:
        brain = Path(ruta_base) if ruta_base is not None else self.ruta_defecto
        if brain is None or not brain.is_dir():
            return
        filtro_low = (filtro_proyecto or "").strip().lower()

        for conv_dir in sorted(brain.iterdir()):
            log_path = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            try:
                if not log_path.is_file():
                    continue
                contenido_crudo = log_path.read_text(encoding="utf-8", errors="replace")
            except (PermissionError, OSError):
                continue
            if filtro_low and filtro_low not in contenido_crudo.lower():
                continue

            eventos: list[EventoNormalizado] = []
            for linea in contenido_crudo.splitlines():
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    ev = json.loads(linea)
                except Exception:
                    continue
                if not isinstance(ev, dict):
                    continue

                ts = str(ev.get("created_at") or ev.get("timestamp") or "")
                ev_type = str(ev.get("type") or "").upper()

                if ev_type == "USER_INPUT":
                    raw_msg = str(ev.get("content") or "")
                    es_wake = "<SYSTEM_MESSAGE>" in raw_msg or "finished with result:" in raw_msg
                    prompt = _extraer_prompt_usuario(raw_msg)
                    eventos.append(
                        EventoNormalizado(
                            tipo="turno",
                            timestamp=ts,
                            tipo_origen_turno="wakeup_sistema" if es_wake else "usuario",
                            prompt_texto=prompt,
                            prompt_chars=len(prompt),
                        )
                    )
                    continue

                if ev_type == "PLANNER_RESPONSE":
                    tool_calls: list[LlamadaHerramienta] = []
                    for tc in ev.get("tool_calls") or []:
                        if not isinstance(tc, dict):
                            continue
                        t_name = str(tc.get("name") or "desconocida")
                        args = tc.get("arguments") or tc.get("args") or {}
                        if isinstance(args, str):
                            args_txt = args
                            try:
                                args = json.loads(args)
                            except Exception:
                                args = {}
                        else:
                            args_txt = json.dumps(args, ensure_ascii=False)
                        if not isinstance(args, dict):
                            args = {}
                        tool_calls.append(
                            LlamadaHerramienta(
                                nombre=t_name,
                                argumentos=args,
                                args_chars=len(args_txt),
                            )
                        )
                    eventos.append(
                        EventoNormalizado(
                            tipo="respuesta",
                            timestamp=ts,
                            modelo=str(ev.get("model") or "").strip(),
                            input_tokens=int(ev.get("input_tokens") or 0),
                            output_tokens=int(ev.get("output_tokens") or 0),
                            cache_read_tokens=int(ev.get("cache_read_tokens") or 0),
                            tool_calls=tool_calls,
                        )
                    )
                    continue

                if ev_type == "GENERIC":
                    out_txt = str(ev.get("content") or "")
                    eventos.append(
                        EventoNormalizado(
                            tipo="resultado",
                            timestamp=ts,
                            salida_chars=len(out_txt),
                            exit_code=ev.get("exit_code"),
                            truncado=1 if ev.get("truncated_fields") else 0,
                        )
                    )

            yield SesionNormalizada(
                conversation_id=conv_dir.name,
                origen=self.nombre,
                eventos=eventos,
            )


class AdaptadorOpenCode(AdaptadorTranscript):
    """Adaptador real para bases SQLite locales de OpenCode (`session_v2`, `session_message`, `session_part`)."""

    nombre = "opencode"
    implementado = True
    ruta_defecto = RUTA_OPENCODE_DEFECTO

    @staticmethod
    def _localizar_db(ruta_base: Optional[Path]) -> Optional[Path]:
        base = Path(ruta_base) if ruta_base is not None else RUTA_OPENCODE_DEFECTO
        if base.is_file() and base.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            return base
        if not base.is_dir():
            return None
        for cand in sorted(base.rglob("*.db")):
            if "opencode" in cand.name.lower():
                return cand
        cands = sorted(base.rglob("*.db"))
        return cands[0] if cands else None

    @staticmethod
    def _nombre_modelo(raw_model: Any) -> str:
        if isinstance(raw_model, dict):
            return str(raw_model.get("id") or raw_model.get("modelID") or "").strip()
        s = str(raw_model or "").strip()
        if s.startswith("{"):
            try:
                d = json.loads(s)
                if isinstance(d, dict):
                    return str(d.get("id") or d.get("modelID") or "").strip()
            except Exception:
                pass
        return s

    def iterar_sesiones(
        self,
        ruta_base: Optional[Path] = None,
        filtro_proyecto: Optional[str] = None,
    ) -> Iterator[SesionNormalizada]:
        db_path = self._localizar_db(ruta_base)
        if db_path is None:
            return
        filtro_low = (filtro_proyecto or "").strip().lower()

        conn = abrir_sqlite_ro(db_path)
        conn.row_factory = sqlite3.Row
        try:
            tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';")}
            if not {"session_v2", "session_part"}.issubset(tablas):
                return

            cols_s = {r[1] for r in conn.execute("PRAGMA table_info(session_v2);")}
            sesiones = conn.execute("SELECT * FROM session_v2 ORDER BY time_created;").fetchall()

            for s in sesiones:
                sd = dict(s)
                sid = str(sd.get("id") or "")
                if not sid:
                    continue
                directorio = str(sd.get("directory") or "")
                titulo = str(sd.get("title") or "")
                if filtro_low and filtro_low not in f"{directorio} {titulo}".lower():
                    continue

                modelo = self._nombre_modelo(sd.get("model"))
                in_tok = int(sd.get("tokens_input") or 0) if "tokens_input" in cols_s else 0
                out_tok = int(sd.get("tokens_output") or 0) if "tokens_output" in cols_s else 0
                cache_tok = int(sd.get("tokens_cache_read") or 0) if "tokens_cache_read" in cols_s else 0
                ts_sesion = str(sd.get("time_created") or "")

                eventos: list[EventoNormalizado] = []
                # Inyecta los tokens agregados de session_v2 en el primer paso asistente (sin duplicar).
                tokens_asignados = False

                partes = conn.execute(
                    "SELECT type, data, time_created FROM session_part WHERE session_id = ? ORDER BY ordinal, time_created;",
                    (sid,),
                ).fetchall()

                for p in partes:
                    p_type = str(p["type"] or "").lower()
                    ts = str(p["time_created"] or ts_sesion)
                    try:
                        pdata = json.loads(p["data"]) if isinstance(p["data"], str) else (p["data"] or {})
                    except Exception:
                        pdata = {}
                    if not isinstance(pdata, dict):
                        pdata = {}

                    if p_type == "text":
                        txt = str(pdata.get("text") or "")
                        if txt:
                            eventos.append(
                                EventoNormalizado(
                                    tipo="turno",
                                    timestamp=ts,
                                    tipo_origen_turno="usuario",
                                    prompt_texto=txt,
                                    prompt_chars=len(txt),
                                )
                            )
                        continue

                    if p_type == "tool":
                        tool_raw = str(pdata.get("tool") or pdata.get("name") or "desconocida").lower()
                        state = pdata.get("state") if isinstance(pdata.get("state"), dict) else {}
                        inp = state.get("input") if isinstance(state.get("input"), dict) else {}
                        out_txt = str(state.get("output") or "")
                        hubo_err = bool(state.get("error")) or str(state.get("status") or "").lower() == "error"

                        if tool_raw == "shell":
                            t_norm = "run_command"
                            args_norm = {"CommandLine": str(inp.get("command") or "")}
                        elif tool_raw == "read":
                            t_norm = "read_file"
                            args_norm = {"Path": str(inp.get("filePath") or inp.get("path") or "")}
                        elif tool_raw == "edit":
                            t_norm = "edit_file"
                            args_norm = {"Path": str(inp.get("filePath") or inp.get("path") or "")}
                        elif tool_raw == "write":
                            t_norm = "write_file"
                            args_norm = {"Path": str(inp.get("filePath") or inp.get("path") or "")}
                        else:
                            t_norm = tool_raw
                            args_norm = inp

                        args_txt = json.dumps(args_norm, ensure_ascii=False)
                        ev_in = 0 if tokens_asignados else in_tok
                        ev_out = 0 if tokens_asignados else out_tok
                        ev_ca = 0 if tokens_asignados else cache_tok
                        tokens_asignados = True

                        eventos.append(
                            EventoNormalizado(
                                tipo="respuesta",
                                timestamp=ts,
                                modelo=modelo,
                                input_tokens=ev_in,
                                output_tokens=ev_out,
                                cache_read_tokens=ev_ca,
                                tool_calls=[
                                    LlamadaHerramienta(
                                        nombre=t_norm,
                                        argumentos=args_norm,
                                        args_chars=len(args_txt),
                                    )
                                ],
                            )
                        )
                        eventos.append(
                            EventoNormalizado(
                                tipo="resultado",
                                timestamp=ts,
                                salida_chars=len(out_txt),
                                exit_code=1 if hubo_err else 0,
                                truncado=0,
                            )
                        )

                if not tokens_asignados and (in_tok or out_tok or cache_tok):
                    eventos.append(
                        EventoNormalizado(
                            tipo="respuesta",
                            timestamp=ts_sesion,
                            modelo=modelo,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            cache_read_tokens=cache_tok,
                        )
                    )

                yield SesionNormalizada(
                    conversation_id=sid,
                    origen=self.nombre,
                    eventos=eventos,
                )
        finally:
            conn.close()


class AdaptadorClaudeCode(AdaptadorTranscript):
    """Interfaz preparada para sesiones JSONL locales de Claude Code.

    Pendiente de implementar mapeo de `usage`, `tool_use` y `tool_result`
    desde `~/.claude/projects/<proyecto>/*.jsonl`.
    """

    nombre = "claude_code"
    implementado = False
    ruta_defecto = RUTA_CLAUDE_DEFECTO

    def iterar_sesiones(
        self,
        ruta_base: Optional[Path] = None,
        filtro_proyecto: Optional[str] = None,
    ) -> Iterator[SesionNormalizada]:
        raise NotImplementedError(
            "El adaptador 'claude_code' tiene la interfaz preparada pero aun no esta implementado. "
            "Implementa `AdaptadorClaudeCode.iterar_sesiones` emitiendo `SesionNormalizada`."
        )


ADAPTADORES_DISPONIBLES: dict[str, type[AdaptadorTranscript]] = {
    "antigravity": AdaptadorAntigravity,
    "opencode": AdaptadorOpenCode,
    "claude_code": AdaptadorClaudeCode,
}


def obtener_adaptador(nombre: str) -> AdaptadorTranscript:
    """Devuelve una instancia del adaptador registrado para `nombre`."""
    clave = (nombre or "antigravity").strip().lower()
    cls = ADAPTADORES_DISPONIBLES.get(clave)
    if cls is None:
        validos = ", ".join(sorted(ADAPTADORES_DISPONIBLES))
        raise ValueError(f"Adaptador desconocido: {nombre!r}. Opciones validas: {validos}.")
    return cls()


def listar_adaptadores() -> list[dict[str, Any]]:
    """Lista los adaptadores registrados y su estado de implementacion."""
    salida: list[dict[str, Any]] = []
    for clave, cls in ADAPTADORES_DISPONIBLES.items():
        inst = cls()
        salida.append(
            {
                "nombre": clave,
                "implementado": bool(inst.implementado),
                "ruta_defecto": str(inst.ruta_defecto) if inst.ruta_defecto else None,
            }
        )
    return salida
