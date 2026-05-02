"""Validador determinístico de Brand Compliance contra reglas extraídas del Brand Vault."""

from __future__ import annotations

from app.knowledge.brand_vault_parser import BrandRules
from app.schemas.content_piece import ContentPiece
from app.schemas.validation import ValidationResult


def validate_brand_compliance(
    piece: ContentPiece,
    brand_rules: BrandRules,
) -> ValidationResult:
    """Aplica reglas duras del Brand Vault. NO usa LLM."""
    violations: list[str] = []
    parts = [piece.copy or "", piece.cta or "", " ".join(piece.hashtags)]
    text = " ".join(parts)
    text_lower = text.lower()

    for word in brand_rules.prohibited_words:
        if not word:
            continue
        if word.lower() in text_lower:
            violations.append(f"Palabra prohibida usada: '{word}'")

    for competitor in brand_rules.competitors_not_mentioned:
        if not competitor:
            continue
        if competitor.lower() in text_lower:
            violations.append(f"Competidor mencionado: '{competitor}'")

    for topic in brand_rules.topics_avoided:
        tokens = [t.lower() for t in topic.split() if t]
        if not tokens:
            continue
        if all(t in text_lower for t in tokens):
            violations.append(f"Tema vetado mencionado: '{topic}'")

    if brand_rules.allowed_hashtags:
        allowed_lower = {h.lower().lstrip("#") for h in brand_rules.allowed_hashtags}
        for tag in piece.hashtags:
            if tag.lower().lstrip("#") not in allowed_lower:
                violations.append(f"Hashtag no permitido: {tag}")

    for forbidden in brand_rules.prohibited_hashtags:
        for tag in piece.hashtags:
            if tag.lower().lstrip("#") == forbidden.lower().lstrip("#"):
                violations.append(f"Hashtag prohibido: {tag}")

    return ValidationResult(is_valid=not violations, violations=violations)
