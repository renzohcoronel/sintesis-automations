"""Parser de Brand Vault Markdown → estructura tipada.

El Brand Vault sigue el Anexo A del protocolo (ver docs/03-data-model.md).
Las secciones marcadas como PROHIBIDAS o NO se tocan se extraen como reglas duras.
Las narrativas (voz, persona, pilares) quedan como texto para indexarse en LanceDB.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class BrandRules:
    """Reglas duras consumidas por el Brand Compliance Validator."""

    prohibited_words: list[str] = field(default_factory=list)
    competitors_not_mentioned: list[str] = field(default_factory=list)
    topics_avoided: list[str] = field(default_factory=list)
    allowed_hashtags: list[str] = field(default_factory=list)
    prohibited_hashtags: list[str] = field(default_factory=list)
    formality_level: int | None = None


@dataclass
class BrandVault:
    """Brand Vault parseado: rules duras + secciones narrativas para vector store."""

    client_slug: str
    rules: BrandRules
    sections: dict[str, str]  # nombre canónico → texto markdown completo de la sección
    pillars: dict[str, float] = field(default_factory=dict)


_HEADER_RE = re.compile(r"^##\s+(?:\d+\.\s+)?(.+?)\s*$", re.MULTILINE)

_SECTION_NAMES = {
    "identidad de marca": "identity",
    "voz y tono": "voice_tone",
    "user persona principal": "user_persona",
    "pilares de contenido": "pillars",
    "diccionario seo": "seo",
    "restricciones y compliance": "restrictions",
    "objetivos actuales": "okrs",
}


def _split_sections(markdown: str) -> dict[str, str]:
    """Divide el markdown por headers H2 y devuelve {nombre_canónico: contenido}."""
    matches = list(_HEADER_RE.finditer(markdown))
    sections: dict[str, str] = {}
    for i, match in enumerate(matches):
        title = match.group(1).strip().lower()
        # Normalizar: cortar paréntesis o sufijos tipo "(trimestre Q2 2026)".
        title_root = re.sub(r"\(.*?\)", "", title).strip()
        canonical = _SECTION_NAMES.get(title_root, title_root.replace(" ", "_"))
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        sections[canonical] = markdown[start:end].strip()
    return sections


_BULLET_LIST_RE = re.compile(r"^\s*[-*]\s+(.+)$", re.MULTILINE)


def _extract_field_list(section_text: str, label: str) -> list[str]:
    """Dado un bloque '- **Label:** a, b, c' devuelve ['a', 'b', 'c'].

    El label se busca como prefijo del texto bold (admite sufijos como '(siempre usar)').
    """
    pattern = re.compile(
        rf"-\s*\*\*{re.escape(label)}[^*]*?\*\*\s*(.+?)(?=\n\s*-\s*\*\*|\n\s*$|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(section_text)
    if not match:
        return []
    raw = match.group(1).strip()
    if not raw:
        return []
    # Si el contenido empieza con corchetes informativos tipo [3-5 adjetivos], skip.
    if raw.startswith("[") and raw.endswith("]"):
        return []
    parts = re.split(r"[,;]\s*|\n\s*[-*]\s*", raw)
    return [p.strip().lstrip("#").strip() for p in parts if p.strip()]


def _extract_field_int(section_text: str, label: str) -> int | None:
    pattern = re.compile(
        rf"-\s*\*\*{re.escape(label)}.*?\*\*\s*([0-9]+)",
        re.IGNORECASE,
    )
    match = pattern.search(section_text)
    return int(match.group(1)) if match else None


_PILLAR_RE = re.compile(
    r"-\s*\*\*([A-Za-zÀ-ÿ]+)\s*\(\s*(\d+)\s*%\s*\)\s*:?\*\*",
    re.IGNORECASE,
)


def _extract_pillars(section_text: str) -> dict[str, float]:
    pillars: dict[str, float] = {}
    for match in _PILLAR_RE.finditer(section_text):
        name = match.group(1).strip().lower()
        pct = int(match.group(2)) / 100.0
        pillars[name] = pct
    return pillars


def parse_brand_vault(markdown: str, client_slug: str) -> BrandVault:
    """Parsea texto markdown de un Brand Vault."""
    sections = _split_sections(markdown)

    voice = sections.get("voice_tone", "")
    seo = sections.get("seo", "")
    restrictions = sections.get("restrictions", "")
    pillars_section = sections.get("pillars", "")

    rules = BrandRules(
        prohibited_words=_extract_field_list(voice, "Palabras/frases PROHIBIDAS"),
        competitors_not_mentioned=_extract_field_list(
            restrictions, "Competidores que NO se mencionan"
        ),
        topics_avoided=_extract_field_list(restrictions, "Temas que NO se tocan"),
        allowed_hashtags=(
            _extract_field_list(seo, "Hashtags core")
            + _extract_field_list(seo, "Hashtags rotativos por pilar")
        ),
        prohibited_hashtags=_extract_field_list(seo, "Hashtags PROHIBIDOS"),
        formality_level=_extract_field_int(voice, "Nivel de formalidad"),
    )
    pillars = _extract_pillars(pillars_section)

    return BrandVault(
        client_slug=client_slug,
        rules=rules,
        sections=sections,
        pillars=pillars,
    )


def parse_brand_vault_file(path: Path | str, client_slug: str) -> BrandVault:
    p = Path(path)
    return parse_brand_vault(p.read_text(encoding="utf-8"), client_slug)
