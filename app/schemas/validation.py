"""Schemas de salida de los validators."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ValidationResult(BaseModel):
    is_valid: bool
    violations: list[str] = Field(default_factory=list)
