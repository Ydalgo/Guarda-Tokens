# Integraciones de Guarda Tokens (`gt`)

Plantillas portables (Windows, Linux y macOS) para imponer el uso obligatorio de la triada **`gt` + `norma` + `gtm`** en cada agente (fallback nativo **solo** si alguno de los 3 falla o no esta instalado):

| Agente | Plantilla | Destino habitual |
| :--- | :--- | :--- |
| **Antigravity** | [`antigravity/AGENTS_RULE.md`](antigravity/AGENTS_RULE.md) | `AGENTS.md` del repositorio o regla global del usuario |
| **OpenCode** | [`opencode/AGENTS.md`](opencode/AGENTS.md) y [`opencode/opencode.json`](opencode/opencode.json) | Raiz del proyecto o `~/.config/opencode/` |
| **Codex** | [`codex/AGENTS.md`](codex/AGENTS.md) | `AGENTS.md` del proyecto o `~/.codex/` |
| **Claude Code / Desktop** | [`claude_code/CLAUDE.md`](claude_code/CLAUDE.md) | `CLAUDE.md` del proyecto o `~/.claude/` |

## Instalacion rapida en cualquier equipo
```powershell
pip install -e .
gt deps
```
*(Comprueba `python >= 3.10`, cero dependencias obligatorias y disponibilidad de `gtm`/`node`.)*
