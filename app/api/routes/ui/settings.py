"""UI /settings: API keys (Anthropic + OpenAI + OpenRouter) + provider/modelo activo.

Handlers async porque la validación de keys contra los providers usa los SDK
async con timeout. El POST **siempre devuelve 200** (patrón `pieces/_edit_form.html`):
los errores van como `form_error` en el contexto del template re-renderizado,
porque HTMX por defecto no hace swap en respuestas non-2xx.

Multi-provider (U5):
- 3 slots de API key (uno por provider) en `app_settings`, todos con la misma
  asimetría is-not-None vs falsy (`""` = explicit clear, no fallback al env).
- `default_provider` + `default_model` cross-validados al guardar.
- Validación al guardar replica el patrón Anthropic para los tres providers
  (OpenRouter usa AsyncOpenAI con base_url).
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
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from openai import (
    APIConnectionError as OpenAIConnectionError,
)
from openai import (
    APIStatusError as OpenAIStatusError,
)
from openai import (
    APITimeoutError as OpenAITimeoutError,
)
from openai import (
    AsyncOpenAI,
)
from openai import (
    AuthenticationError as OpenAIAuthError,
)
from sqlalchemy.orm import Session

from app.agents.base import resolve_runtime_settings
from app.api.deps import get_db, templates
from app.core.constants import (
    MODEL_CATALOG,
    PROVIDERS,
    ModelEntry,
    Provider,
)
from app.core.logging import get_logger
from app.db.models.app_settings import AppSettings
from app.db.repositories import app_settings_repo

logger = get_logger(__name__)

router = APIRouter()

VALIDATE_TIMEOUT_S = 5.0
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Mapeo `provider → label legible` para mensajes de error consistentes.
_PROVIDER_LABEL: dict[Provider, str] = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
}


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


def _model_options_for(provider: Provider) -> list[ModelEntry]:
    return MODEL_CATALOG[provider]


def _build_context(
    db: Session,
    *,
    keys_typed: dict[Provider, str] | None = None,
    provider_typed: str | None = None,
    model_typed: str | None = None,
    form_error: str | None = None,
    form_warning: str | None = None,
    saved_at: str | None = None,
) -> dict[str, object]:
    """Arma el contexto para renderizar el form.

    `keys_typed` / `provider_typed` / `model_typed` permiten retener los valores
    tipeados tras un error de validación (R2: "retiene typed value"). En el GET
    inicial son None, en POST con error son los valores del request.
    """
    settings_map = app_settings_repo.get_all(db)
    stored_keys: dict[Provider, str | None] = {
        p: settings_map.get(f"{p}_api_key") for p in PROVIDERS
    }

    # Resolver el provider+modelo "actual" (post-precedencia) para mostrar
    # feedback de qué correrá efectivamente. context_analyst es representativo —
    # los 5 agentes usan la misma resolución salvo override por agente.
    _, current_model, current_provider = resolve_runtime_settings(db, "context_analyst")

    last_save_rows = {
        p: db.get(AppSettings, f"{p}_api_key") for p in PROVIDERS
    }

    keys_typed = keys_typed or {}
    selected_provider: Provider = (
        provider_typed if provider_typed in PROVIDERS else current_provider  # type: ignore[assignment]
    )

    return {
        "providers": PROVIDERS,
        "provider_labels": _PROVIDER_LABEL,
        "key_masks": {p: _mask_api_key(stored_keys[p]) for p in PROVIDERS},
        "key_values": {
            p: keys_typed.get(p, stored_keys[p] or "") for p in PROVIDERS
        },
        "key_last_saved": {
            p: (
                row.updated_at.strftime("%Y-%m-%d %H:%M:%S")
                if (row := last_save_rows[p]) is not None
                else None
            )
            for p in PROVIDERS
        },
        "provider_current": current_provider,
        "provider_selected": selected_provider,
        "model_id_current": current_model,
        "model_id_selected": model_typed or current_model,
        "model_options": _model_options_for(selected_provider),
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
    """
    try:
        client = AsyncAnthropic(api_key=api_key, timeout=VALIDATE_TIMEOUT_S)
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


async def _validate_against_openai_compat(
    api_key: str, *, base_url: str | None, label: str
) -> tuple[str, str | None]:
    """Validador genérico para OpenAI y OpenRouter (ambos OpenAI-compatible).

    `base_url=None` → cliente OpenAI directo. `base_url=OPENROUTER_BASE_URL` →
    valida contra OpenRouter usando el mismo SDK. Misma semántica que el handler
    de Anthropic.
    """
    try:
        client_kwargs: dict[str, object] = {
            "api_key": api_key,
            "timeout": VALIDATE_TIMEOUT_S,
        }
        if base_url is not None:
            client_kwargs["base_url"] = base_url
        client = AsyncOpenAI(**client_kwargs)  # type: ignore[arg-type]
        await client.models.list()
    except OpenAIAuthError as exc:
        return "rejected", f"{label} rechazó la key (401): {exc}"
    except (OpenAITimeoutError, OpenAIConnectionError, TimeoutError) as exc:
        return "unreachable", f"No se pudo contactar a {label} ({type(exc).__name__})"
    except OpenAIStatusError as exc:
        if exc.status_code == 401:
            return "rejected", f"{label} rechazó la key (401): {exc}"
        return "unreachable", f"{label} respondió {exc.status_code}: {exc}"
    except Exception as exc:
        logger.exception(
            f"{label.lower()}_validation_unexpected_error", error=str(exc)
        )
        return "unreachable", f"Error inesperado validando la key ({type(exc).__name__})"
    return "ok", None


async def _validate_key_for(
    provider: Provider, api_key: str
) -> tuple[str, str | None]:
    if provider == "anthropic":
        return await _validate_against_anthropic(api_key)
    if provider == "openai":
        return await _validate_against_openai_compat(
            api_key, base_url=None, label="OpenAI"
        )
    if provider == "openrouter":
        return await _validate_against_openai_compat(
            api_key, base_url=OPENROUTER_BASE_URL, label="OpenRouter"
        )
    raise ValueError(f"provider desconocido: {provider!r}")


@router.get("/settings", response_class=HTMLResponse)
def settings_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="settings/edit.html",
        context=_build_context(db),
    )


@router.get("/settings/models", response_class=HTMLResponse)
def settings_model_options(
    request: Request, provider: str, db: Session = Depends(get_db)
) -> HTMLResponse:
    """Partial HTMX: lista de modelos del provider elegido.

    Disparado por el `<select name="default_provider">` con `hx-trigger="change"`
    cuando el operador cambia de provider en el form. Retorna un `<select>` ya
    pre-poblado que reemplaza el contenedor del select de modelo.
    """
    if provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Provider inválido: {provider!r}")
    typed_provider: Provider = provider
    _, current_model, _ = resolve_runtime_settings(db, "context_analyst")
    return templates.TemplateResponse(
        request=request,
        name="settings/_model_select.html",
        context={
            "model_options": _model_options_for(typed_provider),
            "model_id_selected": current_model,
        },
    )


@router.post("/settings", response_class=HTMLResponse)
async def settings_save(
    request: Request,
    db: Session = Depends(get_db),
    anthropic_api_key: str = Form(default=""),
    openai_api_key: str = Form(default=""),
    openrouter_api_key: str = Form(default=""),
    default_provider: str = Form(default=""),
    default_model: str = Form(default=""),
    confirm_clear_anthropic: str = Form(default=""),
    confirm_clear_openai: str = Form(default=""),
    confirm_clear_openrouter: str = Form(default=""),
) -> HTMLResponse:
    """Guarda la configuración. **Siempre devuelve 200**: errores en contexto.

    Flujo (fail-fast antes de tocar SQLite o llamar a providers):
      1. Validar `default_provider` ∈ PROVIDERS (defensa contra dropdown manipulado).
      2. Validar `default_model` ∈ MODEL_CATALOG[default_provider] (cross-validation R11).
      3. Validar que el provider activo tenga key (R10) — considerando typed value + stored row.
      4. Para cada key que cambió y vino vacía sin confirm → form_error.
      5. Para cada key que cambió y no vino vacía → validar contra el provider; rejected bloquea.
      6. Persistir provider, model y las keys que pasaron validación.
    """
    typed_keys_raw: dict[Provider, str] = {
        "anthropic": anthropic_api_key.strip(),
        "openai": openai_api_key.strip(),
        "openrouter": openrouter_api_key.strip(),
    }
    confirm_clear: dict[Provider, bool] = {
        "anthropic": confirm_clear_anthropic == "1",
        "openai": confirm_clear_openai == "1",
        "openrouter": confirm_clear_openrouter == "1",
    }
    typed_provider = default_provider.strip()
    typed_model = default_model.strip()

    def _err(msg: str) -> HTMLResponse:
        ctx = _build_context(
            db,
            keys_typed=typed_keys_raw,
            provider_typed=typed_provider,
            model_typed=typed_model,
            form_error=msg,
        )
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    # 1. Provider válido
    if typed_provider not in PROVIDERS:
        return _err(f"Provider no soportado: {typed_provider!r}")
    active_provider: Provider = typed_provider

    # 2. Model pertenece al catálogo del provider
    catalog_ids = {entry["id"] for entry in MODEL_CATALOG[active_provider]}
    if typed_model not in catalog_ids:
        return _err(
            f"Modelo {typed_model!r} no pertenece al provider "
            f"{_PROVIDER_LABEL[active_provider]}."
        )

    # 3. Stored state para detectar cambios y resolver "key disponible para el active_provider"
    stored_keys: dict[Provider, str | None] = {
        p: app_settings_repo.get(db, f"{p}_api_key") for p in PROVIDERS
    }
    stored_provider = app_settings_repo.get(db, "default_provider")
    stored_model = app_settings_repo.get(db, "default_model")

    key_changed: dict[Provider, bool] = {
        p: typed_keys_raw[p] != (stored_keys[p] or "") for p in PROVIDERS
    }
    provider_changed = active_provider != (stored_provider or "")
    model_changed = typed_model != (stored_model or "")

    # 4. Explicit-clear: si una key vino vacía y cambió, requiere confirm.
    for p in PROVIDERS:
        if not typed_keys_raw[p] and key_changed[p] and not confirm_clear[p]:
            return _err(
                f"Para borrar la key de {_PROVIDER_LABEL[p]} tildá la casilla de "
                f"confirmación. El sistema fallará con error de auth para ese "
                f"provider hasta que se setee una nueva."
            )

    # 5. Provider activo debe tener key disponible (R10).
    # `key_disponible` = (typed no vacío) OR (stored es no-None y no-vacío).
    typed_for_active = typed_keys_raw[active_provider]
    stored_for_active = stored_keys[active_provider]
    key_disponible = bool(typed_for_active) or bool(stored_for_active)
    if not key_disponible:
        return _err(
            f"La key de {_PROVIDER_LABEL[active_provider]} está vacía — no podés "
            f"activar ese provider sin una key válida. Cargá la key abajo y volvé "
            f"a guardar."
        )

    # 6. Validar las keys que cambiaron y no son vacías. Recolectar warnings; un
    # solo `rejected` bloquea todo (no save parcial de provider/model con keys
    # rotas).
    warnings: list[str] = []
    validated_keys: dict[Provider, str] = {}  # keys que pasaron validación y se persisten
    for p in PROVIDERS:
        if not key_changed[p]:
            continue
        if not typed_keys_raw[p]:
            # explicit clear (ya confirmado en step 4)
            validated_keys[p] = ""
            continue
        outcome, detail = await _validate_key_for(p, typed_keys_raw[p])
        if outcome == "rejected":
            return _err(detail or f"{_PROVIDER_LABEL[p]} rechazó la key.")
        if outcome == "unreachable":
            warnings.append(
                f"{_PROVIDER_LABEL[p]}: {detail} — guardada sin validar."
            )
        validated_keys[p] = typed_keys_raw[p]

    # 7. Persistir. Orden: keys → provider → model. Cualquier write parcial es
    # internamente consistente (la cross-validation ya pasó).
    for p, value in validated_keys.items():
        app_settings_repo.upsert(db, name=f"{p}_api_key", value=value)
    if provider_changed:
        app_settings_repo.upsert(db, name="default_provider", value=active_provider)
    if model_changed:
        app_settings_repo.upsert(db, name="default_model", value=typed_model)

    nothing_changed = (
        not validated_keys and not provider_changed and not model_changed
    )
    if nothing_changed:
        ctx = _build_context(
            db, form_warning="Sin cambios — no se actualizó nada.", saved_at=None
        )
        return templates.TemplateResponse(
            request=request, name="settings/_form.html", context=ctx
        )

    logger.info(
        "settings_saved",
        keys_updated=list(validated_keys.keys()),
        provider_updated=provider_changed,
        model_updated=model_changed,
        active_provider=active_provider,
    )
    ctx = _build_context(
        db,
        form_warning=" / ".join(warnings) if warnings else None,
        saved_at=_now_str(),
    )
    return templates.TemplateResponse(
        request=request, name="settings/_form.html", context=ctx
    )


def _now_str() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
