---
type: component
name: validators
path: app/validators
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas, components/knowledge]
depended_by: [components/agents-content]
owners: []
tags: [validation, deterministic, brand-compliance, format]
---

## Purpose

Deterministic Python validators that gate every `ContentPiece` produced by the Copy Generator. **The hard rules live here, not in prompts.** Per CLAUDE.md: the LLM does generation; deterministic validation is Python. Each validator returns a `ValidationResult` with a list of human-readable Spanish violations.

Three modules:

- **`brand_compliance`** — applies `BrandRules` extracted from the client's Brand Vault: prohibited words, competitors not to mention, topics avoided, allowed/prohibited hashtags. Topic checks pass only if **all** tokens of the topic appear together in the text (`app/validators/brand_compliance.py:32-37`), to reduce false positives.
- **`format_validator`** — enforces per-platform `copy_max` / `hashtags_max` (from `app.core.constants.PLATFORM_LIMITS`), valid hashtag character set (`A-Za-z0-9_`), URL well-formedness, and the naming convention (delegates to `naming_parser`). Cross-checks that the parsed naming date matches `piece.date` and that the parsed client token matches `client_slug.upper()`.
- **`naming_parser`** — small parse/build/validate module for `YYYYMMDD_CLIENTE_PILAR_FORMATO`. Used by both the Strategy Coordinator (to attach `title`) and the Format Validator (to verify it).

The Strategy Coordinator runs both `validate_brand_compliance` and `validate_format` after each Copy Generator call, concatenates their `violations`, and feeds them back as input to the next retry until the budget (2) is exhausted (`app/agents/content/strategy_coordinator.py:54-91`).

## Public API

- `app.validators.brand_compliance.validate_brand_compliance(piece, brand_rules) -> ValidationResult`.
- `app.validators.format_validator.validate_format(piece, client_slug=None) -> ValidationResult`.
- `app.validators.naming_parser`:
  - `ParsedName` (frozen dataclass: `publication_date`, `client_token`, `pillar_token`, `format_token`).
  - `parse(name) -> ParsedName` (raises `ValueError` on bad format).
  - `is_valid(name) -> bool`.
  - `build(publication_date, client_slug, pillar, content_format) -> str`.
- Constants: `URL_REGEX`, `INVALID_HASHTAG_CHARS` (module-level in `format_validator`), `NAMING_RE` (in `naming_parser`).

## Dependencies

- **Internal**: `app.core.constants.{PLATFORM_LIMITS, NAMING_CONVENTION_REGEX}`, `app.schemas.{content_piece.ContentPiece, validation.ValidationResult}`, `app.knowledge.brand_vault_parser.BrandRules`.
- **External**: stdlib `re` only.

## Quirks

_(none documented yet)_

## Sources

- `app/validators/brand_compliance.py:10-50` — rule application order: prohibited_words, competitors, topics, allowed/prohibited hashtags
- `app/validators/brand_compliance.py:32-37` — topic match requires all tokens (AND, not OR)
- `app/validators/format_validator.py:16-70` — limits + naming cross-check + URL trivial parse
- `app/validators/naming_parser.py:14-56` — `ParsedName`, `parse`, `is_valid`, `build`
- `app/core/constants.py:24` — `NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z]+_[A-Z]+$"`
