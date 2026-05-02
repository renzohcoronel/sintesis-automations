"""Excepciones custom del sistema."""

from __future__ import annotations


class AppError(Exception):
    """Excepción base de la aplicación."""


class ConfigurationError(AppError):
    """Error de configuración (ej: variable de entorno faltante)."""


class ExternalServiceError(AppError):
    """Falla en una integración externa."""

    def __init__(self, service: str, message: str) -> None:
        self.service = service
        super().__init__(f"[{service}] {message}")


class ValidationError(AppError):
    """Error de validación de schemas o reglas duras."""


class AgentExecutionError(AppError):
    """Falla durante la ejecución de un agente."""

    def __init__(self, agent_name: str, message: str) -> None:
        self.agent_name = agent_name
        super().__init__(f"[{agent_name}] {message}")


class ClientNotFoundError(AppError):
    """No se encontró el cliente solicitado."""

    def __init__(self, client_slug: str) -> None:
        self.client_slug = client_slug
        super().__init__(f"Client not found: {client_slug}")
