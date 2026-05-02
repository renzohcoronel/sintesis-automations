"""Helper para cargar prompts.

Tras F2.R7 la fuente de verdad es la tabla `prompts` en SQLite. La función
`seed_prompts_if_empty()` corre al startup y, si la tabla está vacía, importa
los `.md` del directorio `prompts/`. Después del primer arranque los `.md` en
git son ficción versionada — los cambios efectivos se hacen via la UI.

Si la tabla todavía está vacía cuando se llama `load_prompt` (caso edge: la
seed falló), lee del disco como fallback. Sin cache: se lee en cada call.
"""

from __future__ import annotations

from pathlib import Path

from app.db.repositories import prompt_repo
from app.db.session import SessionLocal

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"


def _load_from_disk(relative_path: str) -> str:
    path = PROMPTS_DIR / relative_path
    return path.read_text(encoding="utf-8")


def load_prompt(relative_path: str, **vars: str) -> str:
    """Carga un prompt desde la tabla `prompts` (DB source-of-truth).

    Si la row no existe en DB, fallback al .md del disco para no romper en
    el bootstrap inicial. Sin cache.
    """
    db = SessionLocal()
    try:
        row = prompt_repo.get_by_name(db, relative_path)
        content = row.content if row is not None else _load_from_disk(relative_path)
    finally:
        db.close()
    return content.format(**vars) if vars else content


def seed_prompts_if_empty() -> int:
    """Si la tabla `prompts` está vacía, importa todos los `.md` de PROMPTS_DIR.

    Devuelve el número de prompts importados (0 si ya había datos).
    """
    if not PROMPTS_DIR.exists():
        return 0
    db = SessionLocal()
    try:
        if prompt_repo.count(db) > 0:
            return 0
        imported = 0
        for md_file in sorted(PROMPTS_DIR.rglob("*.md")):
            relative = md_file.relative_to(PROMPTS_DIR).as_posix()
            content = md_file.read_text(encoding="utf-8")
            prompt_repo.upsert(db, name=relative, content=content)
            imported += 1
        return imported
    finally:
        db.close()
