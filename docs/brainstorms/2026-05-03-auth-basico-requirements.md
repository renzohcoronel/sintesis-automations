# Auth básico — Requirements

**Fecha:** 2026-05-03
**Estado:** Listo para planning
**Scope:** Standard

## Problema

Hoy la app no tiene auth. La defensa es el bind a `127.0.0.1` y el escape hatch `ALLOW_NON_LOOPBACK=1`. Eso bloquea cualquier despliegue compartido (operadores remotos, demo, staging). La única razón por la que el server sigue siendo loopback-only es que no hay quién valide identidad.

Necesitamos un sistema de autenticación **simple** que permita a un equipo chico operar la app desde fuera del loopback, sin sumar build steps, frontends nuevos, ni complejidad que no use.

## Goals

- Un usuario con email + password puede iniciar sesión y operar toda la UI actual.
- Las rutas de la UI y los triggers (`/`, `/clients/*`, `/pieces/*`, `/triggers/*`, `/service-plans/*`) requieren sesión activa.
- Cualquier usuario activo puede hacer CRUD de otros usuarios (sin roles — son pares).
- El stack se mantiene server-rendered: HTMX sigue devolviendo fragmentos HTML, sin JSON cliente↔servidor.
- Una vez shippeado, podemos quitar la guarda hardcoded de `127.0.0.1` y ALLOW_NON_LOOPBACK.

## Non-goals

- Roles, RBAC, permisos finos. (Cuando aparezca el caso de uso se evalúa, no antes.)
- Signup público / autoservicio. Solo creación interna por usuarios existentes.
- Password reset por email. No hay servicio de mail en el stack y no se introduce uno acá.
- 2FA, OAuth, SSO.
- Multi-tenancy (clientes externos viendo solo su grilla). Los `clients` del modelo siguen siendo entidades de negocio, no usuarios.
- Audit log inmutable de logins. `last_login_at` alcanza para v1.
- Sesiones revocables / "logout en todos los dispositivos". Cookie stateless = no hay store para revocar.

## Decisiones de producto (cerradas en brainstorm)

| Decisión | Elección | Por qué |
|---|---|---|
| Mecanismo | Login form + cookie de sesión firmada | Idiomático en server-rendered + HTMX. Cero JSON. |
| Identificador de login | Email | Estándar; usable como contacto aunque no haya recovery automatizado. |
| Roles | Ninguno | Equipo chico, todos pares. Evita migración futura sin diseño. |
| Storage de sesión | Cookie firmada (stateless) | Sin tabla de sesiones, sin invalidación remota. Aceptable para este scope. |
| Duración de sesión | 30 días sliding | Re-firmamos el cookie en cada request autenticada. |
| Hashing | bcrypt vía `passlib[bcrypt]` | Battle-tested, suficiente para el scope. |
| Bootstrap del primer user | Script CLI `scripts/create_user.py` con prompt interactivo de password | Resuelve el huevo y la gallina sin signup público. |
| Reset de password | Cualquier usuario activo puede resetear el de otro desde `/users/{id}/edit` | No hay mail; los pares se ayudan. `/me` para cambiar el propio. |
| Desactivación | Soft (`is_active=False`), nunca DELETE | Preserva FK de auditoría futura (`agent_runs`, ediciones de brand vault, etc. — cuando se enganchen). |

## Comportamiento

### Modelo `User`

Tabla `users` con: `id`, `email` (unique), `password_hash`, `full_name`, `is_active` (bool, default true), `created_at`, `updated_at`, `last_login_at` (nullable).

### Flujo de login

1. GET `/login` → form Pico simple (email, password, botón Submit). No usa HTMX.
2. POST `/login` → busca user por email, verifica hash con `passlib`, valida `is_active=True`. En éxito: setea cookie firmada, redirect 303 a `?next=` (validado contra path interno) o a `/`. En fallo: re-renderiza form con error genérico ("Credenciales inválidas") — sin distinguir email-no-existe vs password-mal.
3. GET `/logout` o POST `/logout` → borra cookie, redirect a `/login`.

### Protección de rutas

- Dependency `get_current_user` en `app/api/deps.py` lee cookie, verifica firma, carga `User` desde DB, valida `is_active`.
- Rutas públicas: `/login`, `/logout`, `/health`, `/health/detailed`, `/static/*`.
- Todas las demás (UI + API actuales) requieren `Depends(get_current_user)`.
- **Distinción HTML vs HTMX al fallar auth:**
  - Request normal (no header `HX-Request`): redirect 303 a `/login?next=<path>`.
  - Request HTMX (header `HX-Request: true`): response 401 + header `HX-Redirect: /login`. HTMX navega solo.

### CRUD de usuarios

Mismo patrón que `/service-plans` (ya existe en el repo).

| Método | Path | Comportamiento |
|---|---|---|
| GET | `/users` | Lista con email, nombre, activo, último login. |
| GET | `/users/new` | Form crear (email, full_name, password, password_confirm). |
| POST | `/users` | Valida unicidad de email, hashea, crea `is_active=True`. |
| GET | `/users/{id}/edit` | Form editar (email, full_name, is_active, password opcional). |
| POST | `/users/{id}` | Update. Si `password` viene vacío no se toca. Si `is_active=False` y es el propio user logged, error explícito (no podés desactivarte a vos mismo). |
| POST | `/users/{id}/deactivate` | Atajo desde la lista; mismo guard de auto-desactivación. |
| GET | `/me` | Form para cambiar el propio password (current + new + confirm). |
| POST | `/me/password` | Verifica current, hashea new, persiste. |

### Configuración

- `SECRET_KEY` en `.env` (si no existe, se agrega). Generar con `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- Cookie attributes: `httponly=True`, `samesite=lax`, `secure=True` cuando `request.url.scheme == "https"` (auto-detect; no rompe en localhost).
- Cuando se quite el bind hardcoded: documentar en README que `ALLOW_NON_LOOPBACK=1` ya no es necesario y el server puede bindearse a `0.0.0.0` detrás de un reverse proxy con TLS.

## Success criteria

1. `mypy --strict app/` y `ruff check app/` pasan limpio.
2. Sin sesión activa, GET `/` redirige 303 a `/login`.
3. Con sesión válida, todas las rutas de UI cargan sin friction.
4. Logout invalida la sesión local (browser ya no entra a `/`).
5. Crear un user desde `/users/new`, hacer logout, login con ese user, navegar OK.
6. Desactivar un user → ese user no puede iniciar sesión ni mantener sesión activa (próxima request lo expulsa).
7. Un trigger HTMX (ej. `POST /clients/{slug}/generate`) sin sesión devuelve 401 + `HX-Redirect: /login` y el browser navega.
8. La cookie sigue siendo válida 30 días después del último uso si hubo actividad intermedia (sliding).

## Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Sesión cookie-only no se puede revocar remotamente. | Aceptado en el scope. Si un usuario se compromete, se rota `SECRET_KEY` (invalida todas las sesiones). |
| `SECRET_KEY` accidentalmente commiteada. | Va a `.env` (ya en `.gitignore`); `.env.example` solo trae placeholder. |
| Auto-desactivación dejaría al equipo sin admins. | Sin roles no hay admins. Pero el guard de "no podés desactivarte a vos mismo" evita el caso pathológico de quedar sin acceso desde tu sesión actual. Si alguien desactiva al último user activo restante, el sistema queda sin login posible — se resuelve corriendo `scripts/create_user.py` de nuevo. (Aceptado.) |
| Sin CSRF token, un sitio externo podría POSTear con cookies del usuario. | `samesite=lax` mitiga el caso clásico (POST cross-site no manda cookie). Si en el futuro se necesita CSRF token explícito, se suma cuando aparezca el caso de uso. |
| El bind 127.0.0.1 hardcoded sigue ahí. | Out of scope para v1 del auth. Una vez shippeado y validado, abrir un follow-up para retirar la guarda y `ALLOW_NON_LOOPBACK`. |

## Dependencias técnicas

- `passlib[bcrypt]` agregado a `pyproject.toml`.
- `itsdangerous` (o el firmado de cookies de Starlette via `SessionMiddleware`) — decisión final en planning. Starlette ya lo trae, así que probablemente sin dependencia nueva.
- Migración Alembic nueva para tabla `users`.
- Modelo `User` en `app/db/models/user.py` registrado en `app/db/models/__init__.py` (load-bearing — sin esto la migración sale vacía).

## Out of scope explícito (para que planning no lo invente)

- Tabla `sessions` en DB.
- Audit log de logins / intentos fallidos.
- Rate limiting de `/login`.
- Token-based auth para una API externa.
- Gestión de "permisos" sobre clients (todos los users ven todos los clients).
- UI para "ver mis sesiones activas".
- Webhook / hook al crear users.

## Próximo paso

`/ce:plan` con este documento como input.
