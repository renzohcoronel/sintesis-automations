"""Trace de invocación de un agente: input/output + métricas para auditoría."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AgentTrace(BaseModel):
    """Snapshot del input/output de un `Agent.arun()`.

    Se persiste como `AgentMessage` para alimentar el timeline + auditoría.
    Los campos de tokens y costo son nullable porque Agno puede omitirlos
    en streaming o ante errores parciales (issues #3161, #2310).
    """

    model_config = ConfigDict(extra="ignore")

    agent_name: str
    system: str
    user: str
    response: str
    model: str | None = None
    finish_reason: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_message_content(self) -> dict[str, Any]:
        """Shape persistido en `AgentMessage.content` (JSON column)."""
        content: dict[str, Any] = {
            "system": self.system,
            "user": self.user,
            "response": self.response,
        }
        if self.model is not None:
            content["model"] = self.model
        if self.finish_reason is not None:
            content["finish_reason"] = self.finish_reason
        if self.extra:
            content["extra"] = self.extra
        return content
