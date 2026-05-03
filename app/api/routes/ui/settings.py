"""UI /settings: API keys (Anthropic + OpenAI + OpenRouter) + provider/modelo activo.

Handlers async porque la validación de keys contra los providers usa los SDK
async con timeout. El POST **siempre devuelve 200** (patrón `pieces/_edit_form.html`):
los errores van como `form_error` en el contexto del template re-renderizado,
porque HTMX por defecto no hace swap en respuestas non-2xx.

Multi-provider:
- 3 slots de API key (uno por provider) en `app_settings`, source-of-truth
  absoluta (no env fallback). Vaciar el campo + guardar = remover la key.
- `default_provider` + `default_model` cross-validados al guardar.
- Validación al guardar contra el provider real (Anthropic SDK / AsyncOpenAI
  con o sin base_url para OpenAI/OpenRouter).
"""

from __future__ import annotations

import os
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
from app.api.deps import get_current_user, get_db, templates
from app.core.constants import (
    MODEL_CATALOG,
    PROVIDER_LABELS,
    PROVIDERS,
    ModelEntry,
    Provider,
)
from app.core.logging import get_logger
from app.db.models.app_settings import AppSettings
from app.db.repositories import app_settings_repo

logger = get_logger(__name__)

router = APIRouter(dependencies=[Depends(get_current_user)])

VALIDATE_TIMEOUT_S = 5.0
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Agentes Agno del workflow `content_workflow`. Se chequea por cada uno si
# tiene `AGENT_MODEL_{NAME}` seteado para mostrar el banner de override en la
# UI (override deliberado, no fallback de credenciales).
WORKFLOW_AGENT_NAMES: tuple[str, ...] = (
    "context_analyst",
    "ideator",
    "calendarizer",
    "copy_batch_generator",
    "copy_generator",
)


def _detect_env_overrides() -> list[tuple[str, str]]:
    """Devuelve la lista de `(agent_name, env_value)` con override AGENT_MODEL_* activo.

    Lee `os.environ` en cada request — barato (~5 lookups) y refleja un export
    en runtime sin reiniciar el server.
    """
    overrides: list[tuple[str, str]] = []
    for agent_name in WORKFLOW_AGENT_NAMES:
        value = os.getenv(f"AGENT_MODEL_{agent_name.upper()}")
        if value:
            overrides.append((agent_name, value.strip()))
    return overrides


def _mask_api_key(value: str | None) -> str:
    """Render seguro de la key actual para mostrar al operador.

    - None / ""  → "(no seteada)" — sin distinguir fuentes (SQLite es la única)
    - <8 chars   → "***" (no exponer cleartext, pero indicar que algo hay)
    - >=8 chars  → "<prefijo>...<sufijo>" mostrando 7 prefijo + 4 sufijo
    """
    if not value:
        return "(no seteada)"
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
    tipeados tras un error de validación. En el GET inicial son None y los
    inputs de password se renderizan vacíos — el `key_masks` ya comunica "hay
    una key seteada"; pre-popular el `value` con la cleartext de SQLite expone
    los secretos en el DOM y permite wipes accidentales por Ctrl+A+Delete.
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

    # Display name del modelo current (para el hero card). Cae al id si el
    # modelo viejo ya no está en el catálogo (ej: rotación de modelos).
    current_model_label = current_model
    for entry in MODEL_CATALOG[current_provider]:
        if entry["id"] == current_model:
            current_model_label = entry["display_name"]
            break

    env_overrides = _detect_env_overrides()

    return {
        "providers": PROVIDERS,
        "provider_labels": PROVIDER_LABELS,
        "key_masks": {p: _mask_api_key(stored_keys[p]) for p in PROVIDERS},
        # Boolean por provider — usado por el segmented control para badges
        # "✓ key configurada / ✗ sin key" y para deshabilitar la card.
        "provider_has_key": {p: bool(stored_keys[p]) for p in PROVIDERS},
        # `key_values` solo retiene el valor tipeado del POST (al re-renderizar
        # tras un error). En el GET inicial todos los campos van vacíos — la
        # key stored sigue ahí, sin tocar; vaciar + guardar la remueve, dejar
        # vacío + guardar (sin cambiar nada más) la deja como está.
        "key_values": {p: keys_typed.get(p, "") for p in PROVIDERS},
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
        "model_id_current_label": current_model_label,
        "model_id_selected": model_typed or current_model,
        "model_options": _model_options_for(selected_provider),
        "current_provider_key_mask": _mask_api_key(stored_keys[current_provider]),
        "current_provider_key_updated_at": (
            current_row.updated_at.strftime("%Y-%m-%d %H:%M:%S")
            if (current_row := last_save_rows[current_provider]) is not None
            else None
        ),
        "env_overrides": env_overrides,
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
    remove_anthropic_key: str = Form(default=""),
    remove_openai_key: str = Form(default=""),
    remove_openrouter_key: str = Form(default=""),
) -> HTMLResponse:
    """Guarda la configuración. **Siempre devuelve 200**: errores en contexto.

    Semántica de keys:
      - Campo vacío + sin tildar "Remover" → no toca la key (la stored se mantiene).
      - Campo con valor → valida contra el provider; ok/unreachable persiste, rejected bloquea.
      - Tildar "Remover key de X" → la key se borra (se persiste como "").
      - Tildar "Remover" + escribir un valor en el mismo provider → form_error
        (intent ambiguo, evita perder data por click accidental).

    Flujo (fail-fast antes de tocar SQLite o llamar a providers):
      1. `default_provider` ∈ PROVIDERS.
      2. `default_model` ∈ MODEL_CATALOG[default_provider].
      3. Provider activo no se queda sin key (typed nuevo, stored no vacío, y no
         estamos por borrarla).
      4. Validar las keys nuevas contra cada provider; un rejected bloquea todo.
      5. Persistir provider, model y key updates.
    """
    typed_keys_raw: dict[Provider, str] = {
        "anthropic": anthropic_api_key.strip(),
        "openai": openai_api_key.strip(),
        "openrouter": openrouter_api_key.strip(),
    }
    remove_key: dict[Provider, bool] = {
        "anthropic": remove_anthropic_key == "1",
        "openai": remove_openai_key == "1",
        "openrouter": remove_openrouter_key == "1",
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
            f"{PROVIDER_LABELS[active_provider]}."
        )

    # 3. Intent ambiguo: tildar "Remover" + escribir valor en el mismo provider.
    for p in PROVIDERS:
        if remove_key[p] and typed_keys_raw[p]:
            return _err(
                f"Para {PROVIDER_LABELS[p]} pediste remover la key Y escribiste "
                f"un valor — elegí una sola acción."
            )

    # 4. Stored state.
    stored_keys: dict[Provider, str | None] = {
        p: app_settings_repo.get(db, f"{p}_api_key") for p in PROVIDERS
    }
    stored_provider = app_settings_repo.get(db, "default_provider")
    stored_model = app_settings_repo.get(db, "default_model")

    provider_changed = active_provider != (stored_provider or "")
    model_changed = typed_model != (stored_model or "")

    # 5. Provider activo no puede quedarse sin key (R10):
    #   - typed_for_active no vacío (la nueva key)
    #   - stored_for_active no vacío Y no la estamos por remover
    typed_for_active = typed_keys_raw[active_provider]
    stored_for_active = stored_keys[active_provider] or ""
    will_have_key = bool(typed_for_active) or (
        bool(stored_for_active) and not remove_key[active_provider]
    )
    if not will_have_key:
        return _err(
            f"La key de {PROVIDER_LABELS[active_provider]} quedaría vacía — no podés "
            f"activar ese provider sin una key. Cargá la key abajo y volvé a guardar."
        )

    # 6. Validar las keys nuevas (typed no vacío) y construir el set de upserts.
    # Las keys con typed vacío y sin remove_key no se tocan.
    warnings: list[str] = []
    validated_keys: dict[Provider, str] = {}
    for p in PROVIDERS:
        if remove_key[p]:
            # Solo persistir el remove si la stored realmente tenía algo, sino es no-op.
            if stored_keys[p]:
                validated_keys[p] = ""
            continue
        if not typed_keys_raw[p]:
            continue  # campo vacío sin remove → no tocar
        if typed_keys_raw[p] == stored_keys[p]:
            continue  # mismo valor que stored → no re-validar
        outcome, detail = await _validate_key_for(p, typed_keys_raw[p])
        if outcome == "rejected":
            return _err(detail or f"{PROVIDER_LABELS[p]} rechazó la key.")
        if outcome == "unreachable":
            warnings.append(
                f"{PROVIDER_LABELS[p]}: {detail} — guardada sin validar."
            )
        validated_keys[p] = typed_keys_raw[p]

    # 7. Persistir.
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
