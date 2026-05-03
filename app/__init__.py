"""sintesis-automations app package."""

from __future__ import annotations

import warnings

# Pydantic v2 advierte cuando un Field shadowea un atributo de BaseModel. En
# nuestros schemas el field `copy` (texto publicitario, vocabulario de dominio)
# shadowea `BaseModel.copy()` heredado. Renombrarlo a `copy_text` impactaría
# templates, repos, validators y prompts — el ruido del warning no compensa.
warnings.filterwarnings(
    "ignore",
    message=r'Field name "copy" .* shadows an attribute in parent "BaseModel"',
    category=UserWarning,
)
