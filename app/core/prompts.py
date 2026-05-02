"""Helper para cargar prompts desde Markdown versionado."""

from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"


def load_prompt(relative_path: str, **vars: str) -> str:
    """Carga un prompt desde prompts/ y opcionalmente formatea variables."""
    path = PROMPTS_DIR / relative_path
    content = path.read_text(encoding="utf-8")
    return content.format(**vars) if vars else content
