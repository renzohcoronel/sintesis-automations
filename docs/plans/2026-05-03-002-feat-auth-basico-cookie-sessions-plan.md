---
title: Auth básico con sesiones por cookie
type: feat
status: active
date: 2026-05-03
origin: docs/brainstorms/2026-05-03-auth-basico-requirements.md
---

# Auth básico con sesiones por cookie

## Overview

Sumar autenticación al app FastAPI + Jinja + HTMX. Tabla `users` minimalista (email, password_hash, full_name, is_active), login form con cookie firmada stateless (Starlette `SessionMiddleware`), dependency `get_current_user`, CRUD bajo `/users`, y CLI para bootstrap del primer usuario. Cero JSON entre cliente y servidor — HTMX sigue devolviendo fragmentos HTML. Sin roles, sin signup público, sin password reset por email.

## Problem Frame

Hoy la única defensa es el bind `127.0.0.1` y el escape hatch `ALLOW_NON_LOOPBACK=1`. Eso bloquea cualquier deploy compartido. Necesitamos auth simple para que un equipo chico pueda operar la app desde fuera del loopback sin sumar build steps, frontends nuevos ni complejidad innecesaria. (Ver origin: `docs/brainstorms/2026-05-03-auth-basico-requirements.md`)

## Requirements Trace

- **R1.** Usuario con email + password puede iniciar sesión y operar toda la UI actual.
- **R2.** Rutas de UI y triggers (`/`, `/clients/*`, `/pieces/*`, `/triggers/*`, `/service-plans/*`, `/settings`, etc.) requieren sesión activa.
- **R3.** Cualquier usuario activo puede CRUD de otros usuarios (sin roles).
- **R4.** Sesión stateless en cookie firmada, sliding 30 días.
- **R5.** Bcrypt para hashing.
- **R6.** Bootstrap del primer usuario vía CLI.
- **R7.** Soft-disable (`is_active=False`), nunca DELETE.
- **R8.** HTMX-aware al fallar auth: 401 + `HX-Redirect` para requests con header `HX-Request`, 303 → `/login` para HTML normal.
- **R9.** Sin tabla de sesiones, sin CSRF token, sin password reset por email, sin rate limiting (todos out-of-scope explícitos del origin).

## Scope Boundaries

- Sin roles ni RBAC.
- Sin signup público / autoservicio.
- Sin password reset por email (no hay servicio de mail).
- Sin 2FA, OAuth, SSO.
- Sin multi-tenancy (todos los users ven todos los `clients`).
- Sin audit log de logins (solo `last_login_at`).
- Sin sesiones revocables (cookie stateless → rotar `SECRET_KEY` invalida todo).
- Sin rate limiting de `/login`.

### Deferred to Separate Tasks

- **Retiro del bind `127.0.0.1` hardcoded y `ALLOW_NON_LOOPBACK`** (`app/main.py:__main__`): follow-up PR una vez validado el flujo de auth en staging.
- **Compounding como `docs/solutions/`** del patrón de auth (sugerido por `learnings-researcher`).
- **Update de `brain/components/web.md` y `brain/components/db.md`** post-merge.

## Context & Research

### Relevant Code and Patterns

- **`/service-plans` es el CRUD canónico a clonar** end-to-end:
  - `app/api/routes/ui/service_plans.py` (handlers `list_plans` / `new_plan_form` / `create_plan` / `edit_plan_form` / `edit_plan`)
  - `app/templates/service_plans/{list,form}.html`
  - `app/schemas/service_plan.py` (`ServicePlanCreate` / `ServicePlanUpdate`)
  - `app/db/repositories/service_plan_repo.py` (funciones módulo-level: `get_by_id`, `list_all`, `create`, `update`)
  - `app/db/models/service_plan.py`
- **HTMX edit-pattern:** `app/api/routes/ui/pieces.py::edit_piece` y `approve_override` retornan `HTMLResponse` re-renderizando el detalle completo; HTMX swappea el bloque. Form fields preservados con `edit_values` dict pre-fill ante validation error.
- **FastAPI deps:** `app/api/deps.py` exporta `get_db`, `templates`, `first_error_message`, `field_errors`. Es el entrypoint Jinja de toda la UI.
- **Modelos:** SQLAlchemy 2.0 `Mapped[T]` style. Timestamps hand-rolled (no mixin) — copiar `created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())`. Roles/status como `String(30)` con valores asertados en Python (no SQLAlchemy enums).
- **Repos:** funciones módulo-level, sync `Session` first-arg, repos hacen `commit + refresh`, retornan `None` en miss (route levanta 404). Sin async.
- **CLI scripts:** invocados con `uv run python -m scripts.<name>`. `db = SessionLocal()` en `try/finally`. Idempotencia con `repo.get_by_*` check primero.
- **Settings:** `app/config.py` con `class Settings(BaseSettings)` + `SettingsConfigDict(env_file=".env", case_sensitive=True, extra="allow")`. Singleton `settings`.
- **Migraciones:** SQLite-safe — usar `with op.batch_alter_table(...)` para alters. `op.create_table` directo OK para tablas nuevas. Server defaults bool con `sa.text('1')`. Implementar `downgrade()` siempre.

### Institutional Learnings

- **`app/db/models/__init__.py` es load-bearing** para Alembic autogen (`brain/components/db.md`). Agregar `from app.db.models.user import User` Y append a `__all__` antes de correr `alembic revision --autogenerate`. Verificar el archivo generado lista `op.create_table('users', ...)` antes del `upgrade head`.
- **Repos invocados en startup deben envolver `OperationalError + rollback`** para permitir boot pre-migration. Patrón en `app_settings_repo.get`. Aplica si `get_current_user` corre en una ruta hit at startup, pero como las rutas se invocan post-`upgrade head`, no es preocupación inmediata — el riesgo es solo si en dev alguien arranca el server sin correr migraciones primero. Mantener el patrón defensivo en `get_current_user` por consistencia.
- **No hay precedent de auth/CSRF en `docs/solutions/`** — esto sería una buena adición compounded post-merge.

### External References

- Skip por decisión explícita en Phase 1.2: stack local denso, idiomas FastAPI/Starlette/passlib estándar, patterns a clonar concretos.

## Key Technical Decisions

- **`SECRET_KEY` en env (`.env` + `app/config.py`), no en `app_settings`.** Razón: SessionMiddleware se registra a module-import time, antes de que el lifespan abra DB. Pull desde DB sería awkward + circular. Operacionalmente, `SECRET_KEY` se setea una vez en deploy y rotarlo invalida todas las sesiones — no es una "preferencia" tweakeable desde UI como `anthropic_api_key`. Sí es un patrón distinto al resto de secrets en DB, pero la naturaleza del secret es distinta.
- **Starlette `SessionMiddleware` (built-in, sin dep nueva).** Cookie firmada con `itsdangerous` (que ya viene con Starlette). Atributos: `httponly=True`, `samesite="lax"`, `https_only=False` (por ahora — flip cuando salga loopback en follow-up).
- **`max_age` de cookie en 30 días.** Starlette renueva el cookie en cada response, lo que da efecto sliding sin lógica adicional.
- **`passlib[bcrypt]` como única dep nueva.** Battle-tested, `passlib.context.CryptContext` con `schemes=["bcrypt"]` y `deprecated="auto"` para soportar futuros upgrades sin breaking.
- **`current_user` se inyecta explícitamente al template ctx en cada handler protegido**, no via context processor. FastAPI no tiene un mecanismo built-in tan ergonómico, y un global processor obscurece dependencias. Pasarlo en `templates.TemplateResponse({"request": ..., "current_user": user, ...})`.
- **Helper `_render_with_user`** en `app/api/deps.py` para evitar repetir `current_user=user` en 30+ handlers. Wrapper sobre `templates.TemplateResponse`.
- **Routes de auth (`/login`, `/logout`) y de bootstrap (`/health*`, `/static/*`) son explícitamente públicas.** El resto requiere `Depends(get_current_user)` aplicado a nivel de router (`APIRouter(dependencies=[Depends(get_current_user)])`) para evitar olvidos por handler.
- **Aplicar dep a router-level en cada router protegido**, no globalmente al app. Razón: `/login` y `/health` deben quedar fuera. La separación más natural es: cada `app/api/routes/ui/*.py` y `app/api/routes/triggers.py` y `app/api/routes/clients.py` declaran sus routers con `dependencies=[Depends(get_current_user)]`. `auth.py` y `health.py` no.
- **No se introduce decorator helper** — el `dependencies=[...]` argument de `APIRouter(...)` ya existe y es idiomático.
- **CRUD `/users` no pagina.** Esperamos < 20 users; agregar paginación cuando sea necesario.
- **Auto-desactivación bloqueada con check explícito** (`if user.id == current_user.id and not is_active: raise ValidationError(...)`). Sin necesidad de check global "último user activo" — si el equipo se desactiva colectivamente, `scripts/create_user.py` resuelve. Aceptado por el origin doc.

## Open Questions

### Resolved During Planning

- **¿Env vs DB para `SECRET_KEY`?** → Env. Razón en Decisions arriba.
- **¿Aplicar dep global vs router-level?** → Router-level. `/login`, `/health` deben quedar fuera; mover a router-level evita lista de excepciones.
- **¿Context processor para `current_user` en templates?** → No. Helper `_render_with_user` en deps que wrappea `templates.TemplateResponse`.
- **¿Paginación en `/users`?** → No por ahora. < 20 users esperado.

### Deferred to Implementation

- **Nombre exacto del helper de render** (`render_authenticated`, `_render_with_user`, etc.) — se decide al escribir.
- **Layout exacto de `users/list.html`** — clonar `service_plans/list.html` y ajustar columnas. La tabla concreta se modela en implementación.
- **Si `app/templates/_components/navbar.html` necesita un partial nuevo o se inline el bloque "logged in as X | logout"** — depende de cuán denso sea el markup; decidir mientras se editan.
- **Mensajes de error precisos en `/login`** — uno genérico ("Credenciales inválidas") cubre los tres casos (email no existe, password mal, user inactivo). Revisable.

## High-Level Technical Design

> *Esto ilustra el approach a alto nivel; es directional guidance para review, no implementation specification. El implementer debe tratarlo como contexto, no código a reproducir.*

```mermaid
sequenceDiagram
    participant Browser
    participant SessionMW as SessionMiddleware
    participant Router
    participant Dep as get_current_user
    participant DB

    Browser->>SessionMW: GET / (con cookie)
    SessionMW->>SessionMW: verify+decode cookie firmada<br/>request.session = {...}
    SessionMW->>Router: forward
    Router->>Dep: resolve dep (router.dependencies)
    Dep->>Dep: read request.session["user_id"]
    alt session vacía
        Dep->>Browser: 303 /login?next=/<br/>(o 401 + HX-Redirect si HX-Request)
    else user_id presente
        Dep->>DB: user_repo.get_by_id(user_id)
        alt user None o is_active=False
            Dep->>Browser: 303 /login (clear session)
        else user activo
            Dep-->>Router: User
            Router-->>Browser: render con current_user en ctx
            SessionMW->>Browser: re-firma cookie (sliding)
        end
    end
```

```mermaid
flowchart LR
    A[POST /login] --> B{verify}
    B -- ok --> C[request.session 'user_id' = u.id<br/>update last_login_at]
    C --> D[303 next= or /]
    B -- fail --> E[re-render login.html<br/>422 + form_error]
    F[POST /logout] --> G[request.session.clear]
    G --> H[303 /login]
```

## Implementation Units

- [ ] **Unit 1: Modelo `User`, schemas, repo y migración**

**Goal:** Foundation de datos. Tabla `users`, modelo SQLAlchemy, Pydantic schemas, repository module-level. Sin tocar HTTP, sin tocar middleware. Después de este unit la app sigue funcionando idéntico.

**Requirements:** R1, R5, R7

**Dependencies:** none

**Files:**
- Create: `app/db/models/user.py`
- Modify: `app/db/models/__init__.py` (agregar import + `__all__`)
- Create: `app/schemas/user.py` (`UserCreate`, `UserUpdate`, `PasswordChange`)
- Create: `app/schemas/auth.py` (`LoginRequest`)
- Create: `app/db/repositories/user_repo.py`
- Create: `migrations/versions/<new_id>_add_users.py` (autogenerada y eyeballed)
- Create: `app/core/security.py` (helpers `hash_password`, `verify_password` con `passlib.CryptContext`)
- Modify: `pyproject.toml` (sumar `passlib[bcrypt]>=1.7` a `dependencies`)
- Modify: `.env.example` (sumar `SECRET_KEY=` con comentario "generate: python -c 'import secrets; print(secrets.token_urlsafe(32))'")
- Modify: `app/config.py` (`SECRET_KEY: str = ""` con validador que falle ruidoso si está vacío fuera de tests)

**Approach:**
- Modelo `User`: `id`, `email` (unique index), `password_hash`, `full_name`, `is_active` (server_default `sa.text('1')`), `created_at`, `updated_at` (con `onupdate=func.now()`), `last_login_at` (nullable).
- Schemas con email validation Pydantic (`EmailStr`). `UserCreate.password` con min_length 8, sin requisitos exóticos. `UserUpdate.password` opcional (vacío → no toca).
- Repo: `get_by_id`, `get_by_email`, `list_all`, `count_active`, `create(db, payload, password_hash)`, `update(db, user, *, full_name, email, is_active, password_hash=None)`, `set_active`, `update_last_login`.
- Migración: `alembic revision --autogenerate -m "add users table"`, eyeball que liste `op.create_table('users', ...)`. Implementar `downgrade()` con `op.drop_table`.
- `pyproject.toml`: agregar `passlib[bcrypt]>=1.7,<2`.

**Patterns to follow:**
- `app/db/models/service_plan.py` (Mapped style, timestamps hand-rolled)
- `app/db/repositories/service_plan_repo.py` (módulo-level functions, sync, repo own commit/refresh)
- `app/schemas/service_plan.py` (Pydantic v2 patterns)
- `migrations/versions/8e1fb27c4a51_add_app_settings.py` (estructura de create_table migration)

**Test scenarios:**

Test expectation: none — proyecto sin pytest (verificación es mypy + ruff + curl, per `CLAUDE.md`).

**Verification:**
- `uv run mypy app/` y `uv run ruff check app/` pasan limpio.
- `uv run alembic upgrade head` aplica la migración sin errores.
- `sqlite3 data/app.db ".schema users"` muestra todas las columnas con tipos correctos y unique index en `email`.
- `uv run alembic downgrade -1` y `upgrade head` round-trip OK.
- `uv run python -c "from app.db.models import User; print(User.__tablename__)"` no falla (validación de import wiring).

---

- [ ] **Unit 2: CLI `scripts/create_user.py` para bootstrap**

**Goal:** Script CLI para crear el primer usuario (resuelve el huevo y la gallina sin signup público). Reusable también para crear otros users desde terminal si se necesita.

**Requirements:** R6

**Dependencies:** Unit 1

**Files:**
- Create: `scripts/create_user.py`

**Approach:**
- `argparse` con `--email` (requerido), `--full-name` (requerido), `--password` (opcional — si falta, prompt interactivo con `getpass.getpass()` doble + match check).
- `db = SessionLocal()` en `try/finally`. Check `user_repo.get_by_email` primero, si existe imprimir `"⚠ user con ese email ya existe"` y `return 1`.
- Hashear con `app.core.security.hash_password`, llamar `user_repo.create`. Imprimir `"✓ usuario {email} creado (id={id})"`.
- `if __name__ == "__main__": sys.exit(main())`.

**Patterns to follow:**
- `scripts/seed_dev_data.py` (estructura general, manejo de session)
- `scripts/index_brand_vault.py` (uso de argparse + return code)

**Test scenarios:**

Test expectation: none — proyecto sin pytest.

**Verification:**
- `uv run python -m scripts.create_user --email admin@example.com --full-name "Admin" --password testpass123` crea el row.
- Re-correr con mismo email imprime el aviso y retorna 1.
- Sin `--password` prompts interactivos, validar con dos passwords distintos → error claro.
- `sqlite3 data/app.db "SELECT email, is_active, length(password_hash) FROM users;"` muestra el user con hash bcrypt (60 chars).

---

- [ ] **Unit 3: SessionMiddleware, login/logout routes, `get_current_user` dep**

**Goal:** Auth machinery completa, pero **sin** aplicar protección a rutas existentes. Después de este unit, podés navegar a `/login`, autenticarte, ver una cookie firmada, y `/logout` la borra. Las rutas existentes siguen siendo públicas (eso es Unit 4).

**Requirements:** R1, R4, R5

**Dependencies:** Unit 1, Unit 2 (para tener al menos un user en DB)

**Files:**
- Modify: `app/main.py` (registrar `SessionMiddleware` + `include_router(auth_router)`)
- Create: `app/api/routes/ui/auth.py` (`/login` GET + POST, `/logout` GET + POST)
- Create: `app/templates/auth/login.html`
- Modify: `app/api/deps.py` (sumar `get_current_user`, `get_optional_user`)

**Approach:**
- En `app/main.py`, inmediatamente después de `app = FastAPI(...)`:
  ```
  app.add_middleware(SessionMiddleware,
      secret_key=settings.SECRET_KEY,
      session_cookie="sintesis_session",
      max_age=60*60*24*30,  # 30 días
      same_site="lax",
      https_only=False)  # flip en follow-up cuando salga loopback
  ```
- `get_current_user(request, db=Depends(get_db)) -> User`:
  - Lee `request.session.get("user_id")`. Si None → `_reject_unauthenticated(request)`.
  - `user = user_repo.get_by_id(db, user_id)`. Si None o `not user.is_active` → `request.session.clear()` + `_reject_unauthenticated(request)`.
  - Envuelta en `try/except OperationalError: db.rollback(); _reject_unauthenticated(...)` por consistencia con `app_settings_repo`.
  - Retorna `User`.
- `_reject_unauthenticated(request)` helper privado en `deps.py`:
  - Si `request.headers.get("HX-Request")`: `raise HTTPException(401, headers={"HX-Redirect": f"/login?next={request.url.path}"})`
  - Else: `raise HTTPException(303, headers={"Location": f"/login?next={request.url.path}"})`
  - HTTPException con 303 + Location header funciona en FastAPI (Starlette respeta el header).
- `get_optional_user`: misma lógica pero retorna `User | None` sin levantar. Para `/login` que muestra "ya estás logueado, ir al dashboard?" si aplica.
- `auth.py` routes:
  - `GET /login`: si ya hay user, redirect 303 a `?next=` o `/`. Si no, renderiza `login.html` con `next` opcional preservado en hidden input.
  - `POST /login`: `LoginRequest` Pydantic. `user_repo.get_by_email(...)`. Si None o `verify_password` falla o `not is_active` → re-render `login.html` con error genérico "Credenciales inválidas" (status 422). Si OK → `request.session["user_id"] = user.id`, `user_repo.update_last_login`, redirect 303 a `next` (validado: empieza con `/` y no tiene `//` ni `:`) o `/`.
  - `POST /logout` (forma) y `GET /logout` (link directo desde navbar): `request.session.clear()`, redirect 303 a `/login`.
- Template `login.html`: extends `base.html` (o un `auth_base.html` minimal sin navbar — decidir en implementación). Form Pico simple, sin HTMX.

**Patterns to follow:**
- `app/api/routes/ui/service_plans.py` (estructura de handler, error rendering)
- `app/db/repositories/app_settings_repo.py` (try/except OperationalError + rollback)

**Test scenarios:**

Test expectation: none — proyecto sin pytest.

**Verification:**
- `curl -i http://127.0.0.1:8000/login` retorna 200 + form HTML.
- `curl -c /tmp/cookies.txt -d "email=...&password=..." http://127.0.0.1:8000/login -i` retorna 303 + Location: / + cookie `sintesis_session=...` Set-Cookie con `HttpOnly; SameSite=lax`.
- Con credenciales inválidas: 422 + form re-renderizado con error genérico.
- `curl -b /tmp/cookies.txt http://127.0.0.1:8000/logout -i` retorna 303 + Location: /login + cookie expira.
- Cookie modificada manualmente (firma rota) → ignorada silenciosamente, `request.session` queda vacío en el próximo request.
- `last_login_at` se actualiza después de un login exitoso (verificar con sqlite3).
- `mypy --strict` y `ruff` pasan.
- `next=` validado: `?next=//evil.com` no redirecciona ahí (forzar a `/`).

---

- [ ] **Unit 4: Aplicar `Depends(get_current_user)` a routers existentes**

**Goal:** Proteger todas las rutas excepto `/login`, `/logout`, `/health`, `/health/detailed`, `/static/*`. Después de este unit, navegar sin sesión te manda a `/login`. Triggers HTMX sin sesión devuelven 401 + `HX-Redirect`.

**Requirements:** R2, R8

**Dependencies:** Unit 3

**Files:**
- Modify: `app/api/routes/ui/dashboard.py`
- Modify: `app/api/routes/ui/clients.py` (si existe; verificar)
- Modify: `app/api/routes/ui/cycles.py` (si existe; verificar)
- Modify: `app/api/routes/ui/pieces.py`
- Modify: `app/api/routes/ui/triggers.py`
- Modify: `app/api/routes/ui/service_plans.py`
- Modify: `app/api/routes/ui/settings.py`
- Modify: `app/api/routes/ui/prompts.py` (si existe; verificar)
- Modify: `app/api/routes/clients.py` (API)
- Modify: `app/api/routes/triggers.py` (API)
- Modify: cada handler que use `templates.TemplateResponse` para sumar `current_user` al ctx (ver helper en Unit 6 si se factoriza).

**Approach:**
- En cada `APIRouter(...)` de los archivos arriba, sumar argument: `dependencies=[Depends(get_current_user)]`. Esto aplica a TODOS los handlers del router en una línea por archivo.
- Excepciones explícitas: `app/api/routes/ui/auth.py` (no aplica), `app/api/routes/health.py` (no aplica).
- Cada handler que ya recibe `request: Request` puede recibir adicionalmente `user: User = Depends(get_current_user)` para acceder al user; pero como el dep ya corre router-level, agregarlo per-handler solo cuando el handler usa `user.id` o lo pasa al template.
- Mientras tanto, sumar `current_user` al ctx de templates donde se renderice navbar (mínimo: dashboard, clients, cycles, pieces, service_plans, settings, prompts). El navbar (Unit 6) lo necesita.
- En `app/api/routes/ui/triggers.py` (donde `POST /triggers/generate-all` y `POST /clients/{slug}/generate` ya usan HTMX): el dep router-level + `_reject_unauthenticated` HTMX-aware ya devuelve 401 + `HX-Redirect`. Validar manualmente que HTMX navegue.

**Patterns to follow:**
- Cualquier router del proyecto con `APIRouter(prefix=..., tags=[...])` — solo se le agrega un kwarg.

**Test scenarios:**

Test expectation: none — proyecto sin pytest.

**Verification:**
- Navegador en sesión limpia → `GET /` redirect a `/login?next=/`.
- Login → vuelve al dashboard.
- Logout → `GET /` vuelve a redirect.
- `curl -H "HX-Request: true" http://127.0.0.1:8000/triggers/generate-all -X POST` (sin cookie) retorna 401 + header `HX-Redirect: /login?next=/triggers/generate-all`.
- `curl http://127.0.0.1:8000/health` (sin cookie) retorna 200 (público).
- `curl http://127.0.0.1:8000/static/vendor/htmx.min.js` (sin cookie) retorna 200.
- `mypy --strict` pasa.

---

- [ ] **Unit 5: CRUD UI bajo `/users`**

**Goal:** Lista, crear, editar, desactivar usuarios desde la UI. Cualquier user activo puede operar (sin roles). Refleja exactamente el patrón `/service-plans`.

**Requirements:** R3, R7

**Dependencies:** Unit 4 (para que las nuevas rutas hereden auth)

**Files:**
- Create: `app/api/routes/ui/users.py`
- Create: `app/templates/users/list.html`
- Create: `app/templates/users/form.html`
- Modify: `app/main.py` (`include_router(users_router)`)

**Approach:**
- Router con `prefix="/users"`, `dependencies=[Depends(get_current_user)]`.
- `GET /users`: lista con email, full_name, is_active (badge), last_login_at, link a edit. Botón "Nuevo usuario" → `/users/new`.
- `GET /users/new`: form con email, full_name, password, password_confirm.
- `POST /users`: validar Pydantic + match passwords + unicidad email; en error re-render form con `field_errors`. En éxito → 303 a `/users` con flash via query param `?created=1` (Pico simple alert).
- `GET /users/{id}/edit`: form pre-filled. `password` y `password_confirm` blank (si vacíos → no se toca).
- `POST /users/{id}/edit`: validar; si `is_active=False` y `id == current_user.id` → error inline "no podés desactivarte a vos mismo"; si OK → 303 a `/users`.
- `POST /users/{id}/deactivate` (botón en lista, atajo): mismo guard de auto-desactivación.
- Schema `UserUpdate` permite `password: str | None = None` (vacío = no toca, ≥ 8 chars si presente).

**Patterns to follow:**
- `app/api/routes/ui/service_plans.py` (handlers, error response shape, `_form_error_response` helper si existe — sino inline).
- `app/templates/service_plans/{list,form}.html` (estructura de página, breadcrumb, action button).

**Test scenarios:**

Test expectation: none — proyecto sin pytest.

**Verification:**
- Logged in → `/users` muestra al menos al user actual.
- Crear user nuevo desde `/users/new`, verificar que aparece en lista y permite login con esas credenciales.
- Editar user: cambiar `full_name` sin tocar password → name actualizado, hash intacto (verificar con sqlite3 que `password_hash` no cambió).
- Editar user: ingresar nuevo password → `verify_password(old, hash)` falla, `verify_password(new, hash)` OK.
- Desactivar a otro user → ese user no puede loguearse (re-render con error genérico). Si tenía sesión activa, próxima request lo expulsa (clear session + redirect).
- Auto-desactivación bloqueada con mensaje claro.
- Email duplicado en `/users/new` o `/users/{id}/edit` → error inline.
- `mypy --strict` pasa.

---

- [ ] **Unit 6: `/me` self-service password + navbar updates**

**Goal:** Usuario logged puede cambiar su propio password sin pedirle a otro. Navbar muestra "{full_name} | Logout" como ancla operacional.

**Requirements:** R3 (parcial — self-service tier)

**Dependencies:** Unit 4 (auth aplicada), Unit 5 opcional (puede mergear antes o después)

**Files:**
- Modify: `app/api/routes/ui/users.py` (sumar `GET /me` y `POST /me/password`)
- Create: `app/templates/users/me.html`
- Modify: `app/templates/_components/navbar.html` (sumar bloque user info + logout link)
- Modify: handlers que renderizan `base.html` para asegurar `current_user` en ctx (ya cubierto en Unit 4 mayormente).

**Approach:**
- `GET /me`: render form con campos `current_password`, `new_password`, `new_password_confirm`. No pre-fill nada.
- `POST /me/password`:
  - Validar `verify_password(current_password, current_user.password_hash)` → si falla, 422 + error inline "password actual incorrecto".
  - Validar match `new_password == new_password_confirm` y min_length 8.
  - Hashear new + `user_repo.update(db, current_user, password_hash=...)`.
  - 303 a `/me?changed=1` con flash.
- `navbar.html`: condicional `{% if current_user %}{{ current_user.full_name }} | <a href="/me">Mi cuenta</a> | <a href="/logout">Salir</a>{% endif %}`. Sumar link a `/users` también.

**Patterns to follow:**
- `app/api/routes/ui/service_plans.py` para forma del handler.
- Pico forms idiom.

**Test scenarios:**

Test expectation: none — proyecto sin pytest.

**Verification:**
- Logged in → `/me` muestra form.
- POST con current_password mal → error inline.
- POST con nuevo password → logout no es necesario (sesión sigue válida porque la cookie no contiene el password). Login con nuevo password OK; viejo password rechazado.
- Navbar muestra el `full_name` correcto en cada página protegida; click en "Salir" lleva a `/login`.
- `mypy --strict` pasa.

## System-Wide Impact

- **Interaction graph:** SessionMiddleware se interpola entre Starlette HTTP y todos los routers. Cualquier request entrante decodifica `request.session` antes de hit-routing. `get_current_user` corre como dep en cada router protegido — overhead = 1 query por request HTTP a `users.get_by_id`.
- **Error propagation:** Cookie inválida (firma rota, expirada) → `request.session` viene vacía silenciosamente; el dep `get_current_user` la trata como sesión faltante → redirect a `/login`. Sin 500 en ningún path. `OperationalError` (DB caída) durante `get_current_user` → rollback + redirect a `/login` (mejor que 500). En `/login` mismo, una DB caída sí da 500 — aceptable, no hay fallback.
- **State lifecycle risks:** Sesión en cookie es stateless → si rotás `SECRET_KEY`, todas las sesiones existentes se invalidan instantáneamente. Comunicar en operational notes. Soft-disable (`is_active=False`) **no invalida sesiones existentes inmediatamente** — el dep las descarta en la próxima request, lo cual es correcto pero implica que un user desactivado puede completar el request en curso. Aceptable; documentar.
- **API surface parity:** Los endpoints API (`/api/clients/*`, `/api/triggers/*`) heredan auth router-level igual que la UI. No se mantiene un "API token" separado — para v1 son solo callable desde browser logueado. (Si en el futuro hace falta callable desde scripts externos, reabrir scope.)
- **Integration coverage:** El flow HTMX 401 + `HX-Redirect` requiere validación manual con browser real (no curl) porque depende del runtime JS de HTMX 1.9. Verificar con DevTools en `POST /clients/{slug}/generate` desde botón habilitado, en sesión expirada.
- **Unchanged invariants:** El bind `127.0.0.1` hardcoded en `app/main.py:__main__` **no se modifica** en este plan (deferred). El comportamiento de `ALLOW_NON_LOOPBACK=1` queda igual. La UI sigue server-rendered HTML; HTMX sigue swap-eando fragmentos HTML; no se introduce JSON cliente↔servidor. Las tablas existentes (`clients`, `service_plans`, `okrs`, `content_cycles`, `content_pieces`, `agent_runs`, `brand_vaults`, `brand_vault_versions`, `brand_vault_edits`, `prompts`, `prompt_versions`, `app_settings`) no cambian. Las tablas Agno (`agno_sessions`, `agno_schema_versions`) no cambian. Las rutas existentes mantienen sus paths exactos; solo adquieren un dep router-level.

## Risks & Dependencies

| Riesgo | Mitigación |
|---|---|
| `app/db/models/__init__.py` se olvida de actualizar → migración autogen sale vacía. | Brain quirk documentado; eyeball obligatorio post-`alembic revision`. Verificación en Unit 1 incluye `python -c "from app.db.models import User"`. |
| `SECRET_KEY` queda como string vacío en prod. | Validador en `Settings` que falla ruidoso si `SECRET_KEY == ""` y `os.getenv("ENVIRONMENT") != "test"`. Documentar en `.env.example`. |
| `next=` parameter open redirect. | Validar que empiece con `/` y no contenga `//` o `:` antes de usar como Location. |
| Auto-desactivación deja a un user logueado sin acceso futuro. | Guard explícito en Unit 5 ante `id == current_user.id and is_active=False`. Si todos los users se desactivan colectivamente (no debería pasar): `scripts/create_user.py` resuelve. |
| Cookie sin `https_only=True` en deploy compartido. | Documentar en operational notes que cuando se retire el bind 127.0.0.1 (follow-up PR), también flipear `https_only=True` en SessionMiddleware. |
| Sesión sigue válida tras desactivación hasta el próximo request. | Aceptado y documentado. Cookie stateless → no hay store revocable. Si hace falta revocación inmediata: rotar `SECRET_KEY` (invalida todo). |
| HTMX 401 + `HX-Redirect` no soportado en HTMX < 1.0. | Proyecto vendorea HTMX 1.9.12; soporte confirmado. |
| `mypy --strict` rompe por tipos de `request.session` (Starlette lo tipea como `dict[str, Any]`). | Cast explícito en `get_current_user`: `user_id = request.session.get("user_id"); if not isinstance(user_id, int): ...`. |
| Bcrypt es lento (intencional). Login form sentir lag. | Aceptado — bcrypt cost factor default (~12) es ~250ms en hardware moderno. Sin pre-optimizar. |
| Conflicto de migración si alguien tiene una rama abierta tocando `down_revision`. | Coordinar merge con cualquier rama que toque migraciones (revisar abiertas antes). |

## Documentation / Operational Notes

- **`.env.example`:** documentar `SECRET_KEY` con instrucción de generación (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Comentar que rotarla invalida todas las sesiones.
- **README:** sumar sección "Bootstrap del primer usuario" con `uv run python -m scripts.create_user --email ... --full-name "..."`.
- **CLAUDE.md:** actualizar la sección "Security model" (hoy dice "no auth, no RBAC, no CSRF token. The defense is the bind") para reflejar que ahora hay auth. Mantener el bind hardcoded como defense-in-depth hasta el follow-up. Agregar nota sobre flujo HTMX 401 + `HX-Redirect`.
- **`brain/components/db.md` y `brain/components/web.md`:** update post-merge para reflejar tabla `users`, SessionMiddleware, dep `get_current_user`. Bump `last_verified`. (Trabajo del follow-up.)
- **Compounded learning:** crear `docs/solutions/best-practices/cookie-session-auth-with-htmx.md` post-merge — el patrón HTMX-aware 401 + `HX-Redirect` es no-obvio y compounding lo ayuda al siguiente proyecto.

## Sources & References

- **Origin document:** [docs/brainstorms/2026-05-03-auth-basico-requirements.md](docs/brainstorms/2026-05-03-auth-basico-requirements.md)
- **Patterns referenciados:**
  - `app/api/routes/ui/service_plans.py`
  - `app/api/routes/ui/pieces.py` (HTMX swap pattern)
  - `app/db/models/service_plan.py`, `app/db/repositories/service_plan_repo.py`
  - `app/api/deps.py`
  - `app/db/repositories/app_settings_repo.py` (OperationalError defensive pattern)
  - `migrations/versions/8e1fb27c4a51_add_app_settings.py`
  - `scripts/seed_dev_data.py`, `scripts/index_brand_vault.py`
- **Brain quirks relevantes:** `brain/components/db.md::models-init-load-bearing-for-autogenerate`, `brain/components/web.md` (security baseline).
