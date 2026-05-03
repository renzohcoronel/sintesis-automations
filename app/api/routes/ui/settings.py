"""UI /settings: API key + modelo activo (F2.R1/R2/R3/R4/R7).

Handlers async porque la validación de la key contra Anthropic usa
`AsyncAnthropic.models.list()` con timeout. El POST **siempre devuelve 200**
(patrón `pieces/_edit_form.html`): los errores van como `form_error` en el
contexto del template re-renderizado, porque HTMX por defecto no hace swap
en respuestas non-2xx.
"""

from __future__ import annotations

from datetime import datetime

from anthropic import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncAnthropic,
    AuthenticationError,
)
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.agents.base import resolve_runtime_settings
from app.api.deps import get_db, templates
from app.core.constants import SUPPORTED_MODELS
from app.core.logging import get_logger
from app.db.models.app_settings import AppSettings
from app.db.repositories import app_settings_repo

logger = get_logger(__name__)

router = APIRouter()

ANTHROPIC_VALIDATE_TIMEOUT_S = 5.0


def _mask_api_key(value: str | None) -> str:
    """Render seguro de la key actual para mostrar al operador.

    - None       → "(no seteada)"
    - ""         → "(borrada explícitamente)"  — explicit clear (no fallback al env)
    - <8 chars   → "***" (no exponer cleartext, pero indicar que algo hay)
    - >=8 chars  → "<prefijo>...<sufijo>" mostrando 7 prefijo + 4 sufijo
    """
    if value is None:
        return "(no seteada)"
    if value == "":
        return "(borrada explícitamente)"
    if len(value) < 8:
        return "***"
    return f"{value[:7]}...{value[-4:]}"


def _build_context(
    db: Session,
    *,
    api_key_typed: str | None = None,
    model_typed: str | None = None,
    form_error: str | None = None,
    form_warning: str | None = None,
    saved_at: str | None = None,
) -> dict[str, object]:
    """Arma el contexto para renderizar el form.

    `api_key_typed` y `model_typed` permiten retener los valores tipeados tras
    un error de validación (R2: "retiene typed value"). En el GET inicial son
    None, en POST con error son los valores del request.
    """
    settings_map = app_settings_repo.get_all(db)
    stored_key = settings_map.get("anthropic_api_key")  # None si no hay row

    # Resolver el modelo "actual" (post-precedencia) para mostrar feedback de
    # qué modelo correrá efectivamente. grid_planner es representativo —
    # ambos agentes usan la misma resolución salvo override por agente.
    _, current_model, _ = resolve_runtime_settings(db, "grid_planner")

    last_save_row = db.get(AppSettings, "anthropic_api_key")
    last_save_at = (
        last_save_row.updated_at.strftime("%Y-%m-%d %H:%M:%S")
        if last_save_row is not None
        else None
    )

    return {
        "api_key_masked": _mask_api_key(stored_key),
        "api_key_value": api_key_typed if api_key_typed is not None else (stored_key or ""),
        "model_id_current": current_model,
        "model_options": SUPPORTED_MODELS,
        "model_id_selected": model_typed or current_model,
        "last_save_at": last_save_at,
        "form_error": form_error,
        "form_warning": form_warning,
        "saved_at": saved_at,
    }


async def _validate_against_anthropic(api_key: str) -> tuple[str, str | None]:
    """Llama a `client.models.list()` con timeout para validar la key.

    Devuelve `(outcome, detail)`:
    - `("ok", None)`        : Anthropic respondió 200 — key válida
    - `("rejected", msg)`   : 401 AuthenticationError — key inválida, NO save
    - `("unreachable", msg)`: timeout/connection/5xx/cualquier otra falla — accept con warning

    El bloque `except Exception` final es a propósito: el contrato del handler
    es **siempre 200** (HTMX no swapea non-2xx). Una excepción no anticipada
    aquí no debe escapar y romper ese contrato, así que la traduce a "unreachable"
    con detalle del tipo + log con stack.
    """
    try:
        client = AsyncAnthropic(api_key=api_key, timeout=ANTHROPIC_VALIDATE_TIMEOUT_S)
        await client.models.list()
    except AuthenticationError as exc:
        return "rejected", f"Anthropic rechazó la key (401): {exc}"
    except (APITimeoutError, APIConnectionError, TimeoutError) as exc:
        return "unreachable", f"No se pudo contactar a Anthropic ({type(exc).__name__})"
    except APIStatusError as exc:
        if exc.status_code == 401:
            return "rejected", f"Anthropic rechazó la key (401): {exc}"
        return "unreachable", f"Anthropic respondió {exc.status_code}: {exc}"
    except Exception as exc:
        logger.exception("anthropic_validation_unexpected_error", error=str(exc))
        return "unreachable", f"Error inesperado validando la key ({type(exc).__name__})"
    return "ok", None


@router.get("/settings", response_class=HTMLResponse)
def settings_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="settings/edit.html",
        context=_build_context(db),
    )


@router.post("/settings", response_class=HTMLResponse)
async def settings_save(
    request: Request,
    db: Session = Depends(get_db),
    anthropic_api_key: str = Form(default=""),
    default_model: str = Form(default=""),
    confirm_clear: str = Form(default=""),
) -> HTMLResponse:
    """Guarda la configuración. **Siempre devuelve 200**: errores en contexto.

    Flujo:
      1. Validar `default_model` ∈ SUPPORTED_MODELS (defensa contra dropdown manipulado).
      2. Si key vino vacía sin `confirm_clear=1` → form_error, retiene typed.
      3. Si key vino vacía con `confirm_clear=1` → save "" (explicit clear), no Anthropic.
      4. Si key cambió (no vacía) → validar con Anthropic. 401 → no save; ok/timeout → save.
      5. Si solo cambió el modelo → save directo.
    """
    typed_key = anthropic_api_key.strip()
    typed_model = default_model.strip()
    confirm_clear_set = confirm_clear == "1"

    if typed_model and typed_model not in SUPPORTED_MODELS:
        ctx = _build_context(
            db,
            api_key_typed=typed_key,
            model_typed=typed_model,
            form_error=f"Modelo no soportado: {typed_model}",
        )
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    stored_key = app_settings_repo.get(db, "anthropic_api_key")
    stored_model = app_settings_repo.get(db, "default_model")
    key_changed = typed_key != (stored_key or "")
    model_changed = typed_model != (stored_model or "")

    # Caso explicit clear: empty + confirm
    if not typed_key and key_changed:
        if not confirm_clear_set:
            ctx = _build_context(
                db,
                api_key_typed=typed_key,
                model_typed=typed_model,
                form_error=(
                    "Para borrar la API key tildá la casilla de confirmación. "
                    "El sistema fallará con error de auth hasta que se setee una nueva."
                ),
            )
            return templates.TemplateResponse(
                request=request, name="settings/_form.html", context=ctx
            )
        app_settings_repo.upsert(db, name="anthropic_api_key", value="")
        if typed_model and model_changed:
            app_settings_repo.upsert(db, name="default_model", value=typed_model)
        logger.info("settings_saved", action="explicit_clear_api_key")
        ctx = _build_context(
            db,
            form_warning=(
                "API key borrada explícitamente — runs futuros fallarán con auth error."
            ),
            saved_at=_now_str(),
        )
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    # Caso: la key cambió y no está vacía → validar con Anthropic
    if key_changed and typed_key:
        outcome, detail = await _validate_against_anthropic(typed_key)
        if outcome == "rejected":
            ctx = _build_context(
                db,
                api_key_typed=typed_key,
                model_typed=typed_model,
                form_error=detail or "Anthropic rechazó la key.",
            )
            return templates.TemplateResponse(
                request=request, name="settings/_form.html", context=ctx
            )
        warning = (
            "Anthropic no respondió a tiempo — guardada sin validar. "
            "Verificá manualmente que la key sea correcta."
            if outcome == "unreachable"
            else None
        )
        app_settings_repo.upsert(db, name="anthropic_api_key", value=typed_key)
        if typed_model and model_changed:
            app_settings_repo.upsert(db, name="default_model", value=typed_model)
        logger.info(
            "settings_saved",
            action="api_key_updated",
            validation=outcome,
            model_updated=model_changed,
        )
        ctx = _build_context(db, form_warning=warning, saved_at=_now_str())
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    # Caso: solo cambió el modelo (la key igual a la guardada)
    if model_changed and typed_model:
        app_settings_repo.upsert(db, name="default_model", value=typed_model)
        logger.info("settings_saved", action="model_updated", model=typed_model)
        ctx = _build_context(db, saved_at=_now_str())
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    # Caso: nada cambió
    ctx = _build_context(
        db, form_warning="Sin cambios — no se actualizó nada.", saved_at=None
    )
    return templates.TemplateResponse(
        request=request, name="settings/_form.html", context=ctx
    )


def _now_str() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
