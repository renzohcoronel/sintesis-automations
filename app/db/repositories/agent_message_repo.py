"""Repositorio de AgentMessage: append-only + agregados de tokens/costo por run."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.agent_message import AgentMessage


def append(
    db: Session,
    *,
    agent_run_id: int,
    agent_name: str,
    role: str,
    content: dict[str, Any],
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    cost_usd: float | None = None,
) -> AgentMessage:
    next_seq_stmt = select(func.coalesce(func.max(AgentMessage.sequence_number), 0)).where(
        AgentMessage.agent_run_id == agent_run_id
    )
    next_seq = (db.execute(next_seq_stmt).scalar_one() or 0) + 1
    message = AgentMessage(
        agent_run_id=agent_run_id,
        sequence_number=next_seq,
        role=role,
        agent_name=agent_name,
        content=content,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=cost_usd,
    )
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def list_by_run_id(db: Session, agent_run_id: int) -> list[AgentMessage]:
    stmt = (
        select(AgentMessage)
        .where(AgentMessage.agent_run_id == agent_run_id)
        .order_by(AgentMessage.sequence_number)
    )
    return list(db.execute(stmt).scalars())


def aggregate_metrics_by_run(db: Session, agent_run_id: int) -> dict[str, int | float]:
    """Suma tokens_in + tokens_out (-> tokens_used) y cost_usd para un run."""
    stmt = select(
        func.coalesce(func.sum(AgentMessage.tokens_in), 0),
        func.coalesce(func.sum(AgentMessage.tokens_out), 0),
        func.coalesce(func.sum(AgentMessage.cost_usd), 0.0),
    ).where(AgentMessage.agent_run_id == agent_run_id)
    tokens_in, tokens_out, cost = db.execute(stmt).one()
    return {
        "tokens_used": int(tokens_in) + int(tokens_out),
        "cost_usd": float(cost),
    }
