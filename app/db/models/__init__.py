"""SQLAlchemy models. Importarlos aquí asegura registro en Base.metadata.

LOAD-BEARING: si un modelo no está importado aquí, `alembic revision
--autogenerate` no lo detectará y la migración saldrá vacía.
"""

from app.db.models.agent_run import AgentRun
from app.db.models.app_settings import AppSettings
from app.db.models.brand_vault import BrandVault, BrandVaultVersion
from app.db.models.brand_vault_edit import BrandVaultEdit
from app.db.models.client import Client
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.models.okr import OKR
from app.db.models.prompt import Prompt, PromptVersion
from app.db.models.service_plan import ServicePlan
from app.db.models.user import User

__all__ = [
    "OKR",
    "AgentRun",
    "AppSettings",
    "BrandVault",
    "BrandVaultEdit",
    "BrandVaultVersion",
    "Client",
    "ContentCycle",
    "ContentPiece",
    "Prompt",
    "PromptVersion",
    "ServicePlan",
    "User",
]
