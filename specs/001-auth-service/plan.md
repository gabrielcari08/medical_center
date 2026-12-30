# Technical Plan: User Authentication and Authorization

This plan defines how to implement feature `001-auth-service` according to `specs/001-auth-service/spec.md` and the architecture and conventions in `AGENT.md`.

The implementation lives in the internal authentication service (`services/auth/`), persists only to its own `auth_db` database, and follows the pragmatic hybrid Clean Architecture described in `AGENT.md`: domain, application, infrastructure, and entrypoints layers. All code, identifiers, and database fields are in English; comments and docstrings are in Spanish.

## 1. Functional requirements mapped to technical modules

| Requirement | Spec references | Application / Domain modules | Infrastructure / Entrypoints | Verification |
|---|---|---|---|---|
| FR-01 — User registration (email, password, default role `patient`, auto-incremental integer id) | UC-01, BR-01..BR-07, BR-09, BR-19, W-01, W-02, B-01..B-04 | `domain/entities/user.py`, `domain/repositories/user_repository.py`, `domain/services/password_hasher.py`, `application/dtos/user_dtos.py`, `application/use_cases/user/register_user_use_case.py` | `infrastructure/db/models/user_model.py`, `infrastructure/repositories/postgres_user_repository.py`, `infrastructure/services/argon2_password_hasher.py`, `entrypoints/api/v1/routes/auth_router.py` | Unit tests for entity/DTO/use case; API tests for 201/409/422; integration test with real PostgreSQL unique constraint |
| FR-02 — Login with email and password | UC-02, BR-10..BR-12, W-03, W-04, B-05..B-07 | `application/dtos/auth_dtos.py`, `application/use_cases/user/login_user_use_case.py`, `domain/exceptions/auth_exceptions.py` | `infrastructure/services/argon2_password_hasher.py`, `entrypoints/api/v1/routes/auth_router.py` | Unit tests for normalized credentials and generic failure; API tests for 200/401/422; integration test of full login |
| FR-03 — JWT issuance (60 minutes, no refresh, concurrent sessions) | UC-02, BR-13..BR-16, BR-23, W-03, W-05, W-10 | `domain/services/token_service.py`, `application/dtos/auth_dtos.py`, `application/use_cases/user/login_user_use_case.py` | `infrastructure/services/jwt_token_service.py`, `entrypoints/api/v1/routes/auth_router.py` | Unit tests for claims, TTL, independent tokens; API tests for token response shape; integration test for concurrent sessions |
| FR-04 — Token validation and role-based authorization (`admin`, `receptionist`, `patient`, `doctor`) | BR-16, BR-18, BR-20..BR-23, W-06..W-12, B-08..B-11, B-14, B-16, B-17 | `domain/services/token_service.py`, `domain/entities/user.py` (`Role`), `domain/exceptions/auth_exceptions.py` | `infrastructure/services/jwt_token_service.py`, `entrypoints/api/v1/dependencies.py`, `entrypoints/api/v1/error_handlers.py` | Unit tests for `TokenService` verification and admin guard; API tests for 401/403 behavior |
| FR-05 — Logout without server-side revocation | UC-04, BR-17, BR-20, W-07, B-16 | `application/use_cases/user/logout_use_case.py` | `entrypoints/api/v1/routes/auth_router.py` | API tests confirming 204 with valid token, 401 without valid token, and token remains usable after logout |
| FR-06 — Own basic profile without credentials | UC-03, BR-20, BR-30, W-06, B-08..B-10 | `application/use_cases/user/get_profile_use_case.py`, `application/dtos/user_dtos.py` | `entrypoints/api/v1/routes/auth_router.py`, `entrypoints/api/v1/dependencies.py` | Unit test for profile mapping; API tests for 200/401 and absence of credential fields |
| FR-07 — Admin user listing and role assignment | UC-05, UC-06, BR-21, BR-22, BR-24..BR-29, W-08, W-09, W-11..W-13, B-11..B-15, B-17 | `application/use_cases/user/list_users_use_case.py`, `application/use_cases/user/assign_role_use_case.py`, `application/dtos/user_dtos.py` | `infrastructure/repositories/postgres_user_repository.py`, `entrypoints/api/v1/routes/user_router.py` | Unit tests for all role rules; API tests for 403/404/409/422; integration concurrency test for last-admin protection |
| FR-08 — Bootstrap admin outside public registration | BR-08, BR-25, BR-26 | `application/use_cases/user/bootstrap_admin_use_case.py`, `infrastructure/.../argon2_password_hasher.py` | `entrypoints/cli/bootstrap_admin.py`, `app/config.py` | Unit tests for creation, idempotent existing-admin, conflict with non-admin email; CLI exit-code tests |

Cross-cutting requirements mapped to shared modules:

- **Uniform error responses and validation**: `entrypoints/api/v1/error_handlers.py`, `application/dtos/user_dtos.py`, `application/dtos/auth_dtos.py`.
- **Configuration and secret handling**: `app/config.py` (`pydantic-settings`), root `.env.example`, `docs/configuracion.md`.
- **Persistence and migrations**: `infrastructure/db/base.py`, `infrastructure/db/session.py`, `infrastructure/db/models/user_model.py`, `migrations/`.
- **Dependency injection**: `entrypoints/api/v1/dependencies.py`.

## 2. Folder structure and files

```text
.
├── .env.example                                  # extend with auth-service variables (placeholders only)
├── pyproject.toml                                # add auth runtime/dev dependencies and tests/auth path
├── docs/
│   └── configuracion.md                          # document new auth environment variables
├── services/
│   └── auth/
│       ├── alembic.ini
│       ├── migrations/
│       │   ├── env.py
│       │   ├── script.py.mako
│       │   └── versions/
│       │       └── 0001_create_users_table.py
│       └── app/
│           ├── __init__.py
│           ├── main.py                           # FastAPI app, routers, error handlers, /health
│           ├── config.py                         # Settings and BootstrapAdminSettings
│           ├── domain/
│           │   ├── __init__.py
│           │   ├── entities/
│           │   │   ├── __init__.py
│           │   │   └── user.py                   # Role StrEnum and User dataclass
│           │   ├── repositories/
│           │   │   ├── __init__.py
│           │   │   └── user_repository.py        # UserRepository ABC
│           │   ├── services/
│           │   │   ├── __init__.py
│           │   │   ├── password_hasher.py        # PasswordHasher ABC
│           │   │   └── token_service.py          # TokenPayload and TokenService ABC
│           │   └── exceptions/
│           │       ├── __init__.py
│           │       ├── auth_exceptions.py        # InvalidCredentials, token, forbidden exceptions
│           │       └── user_exceptions.py        # Duplicate email, not found, role-rule exceptions
│           ├── application/
│           │   ├── __init__.py
│           │   ├── dtos/
│           │   │   ├── __init__.py
│           │   │   ├── auth_dtos.py              # LoginInput, LoginOutput
│           │   │   └── user_dtos.py              # Register, profile, summary, assign-role DTOs
│           │   └── use_cases/
│           │       ├── __init__.py
│           │       └── user/
│           │           ├── __init__.py
│           │           ├── register_user_use_case.py
│           │           ├── login_user_use_case.py
│           │           ├── get_profile_use_case.py
│           │           ├── logout_use_case.py
│           │           ├── list_users_use_case.py
│           │           ├── assign_role_use_case.py
│           │           └── bootstrap_admin_use_case.py
│           ├── infrastructure/
│           │   ├── __init__.py
│           │   ├── db/
│           │   │   ├── __init__.py
│           │   │   ├── base.py                   # SQLAlchemy DeclarativeBase
│           │   │   ├── session.py                # engine and session factory
│           │   │   └── models/
│           │   │       ├── __init__.py
│           │   │       └── user_model.py         # SQLAlchemy UserModel
│           │   ├── repositories/
│           │   │   ├── __init__.py
│           │   │   └── postgres_user_repository.py
│           │   └── services/
│           │       ├── __init__.py
│           │       ├── argon2_password_hasher.py
│           │       └── jwt_token_service.py
│           └── entrypoints/
│               ├── __init__.py
│               ├── api/
│               │   ├── __init__.py
│               │   └── v1/
│               │       ├── __init__.py
│               │       ├── dependencies.py
│               │       ├── error_handlers.py
│               │       └── routes/
│               │           ├── __init__.py
│               │           ├── auth_router.py    # register, login, me, logout
│               │           └── user_router.py    # admin list users, assign role
│               └── cli/
│                   ├── __init__.py
│                   └── bootstrap_admin.py
└── tests/
    ├── auth/
    │   ├── conftest.py
    │   ├── unit/
    │   │   ├── domain/
    │   │   │   └── test_user_entity.py
    │   │   ├── application/
    │   │   │   ├── test_dtos.py
    │   │   │   ├── test_register_user_use_case.py
    │   │   │   ├── test_login_user_use_case.py
    │   │   │   ├── test_profile_logout_list_use_cases.py
    │   │   │   ├── test_assign_role_use_case.py
    │   │   │   └── test_bootstrap_admin_use_case.py
    │   │   ├── infrastructure/
    │   │   │   ├── test_settings.py
    │   │   │   ├── test_argon2_password_hasher.py
    │   │   │   └── test_jwt_token_service.py
    │   │   └── api/
    │   │       ├── test_auth_api.py
    │   │       ├── test_user_admin_api.py
    │   │       └── test_error_handlers.py
    │   └── integration/
    │       ├── conftest.py
    │       ├── test_migrations.py
    │       ├── test_postgres_user_repository.py
    │       ├── test_auth_flow_api.py
    │       └── test_role_change_concurrency.py
    └── infrastructure/                             # existing 000 tests; update contract expectations where needed
```

### File responsibilities and boundaries

- **Domain (`app/domain/`)**: no imports of FastAPI, Pydantic, SQLAlchemy, PyJWT, Argon2, or database drivers. Contains `User`, `Role`, repository/service abstractions, and domain exceptions. `User` enforces invariants and exposes `change_role`.
- **Application (`app/application/`)**: one use-case class per operation with constructor-injected abstract collaborators; Pydantic input/output DTOs; no primitive format validation in use cases (handled by DTOs); no duplicated entity invariants; orchestration and repository-backed business rules only (uniqueness, idempotency, self-change, last-admin protection).
- **Infrastructure (`app/infrastructure/`)**: SQLAlchemy 2.0 synchronous model, base, engine/session factory, and repository; Argon2 hasher; PyJWT token service; settings are in `app/config.py` (shared by entrypoints and infrastructure).
- **Entrypoints (`app/entrypoints/` and `app/main.py`)**: FastAPI routers, dependency injection, Bearer extraction, role guards, uniform error handlers, `/health`, and the bootstrap admin CLI. Routers translate HTTP requests to use-case calls and never contain business logic.
- **Migrations (`services/auth/migrations/`)**: Alembic environment reading settings for the database URL; one revision creating the `users` table.
- **External files modified**:
  - `pyproject.toml`: add auth runtime dependencies (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pyjwt`, `argon2-cffi`, `email-validator`) and test dependencies (`pytest`, `httpx`); add `tests/auth` to pytest `testpaths` and `services/auth` to pytest `pythonpath`.
  - `.env.example`: add placeholder entries for `AUTH_JWT_SECRET`, `AUTH_BOOTSTRAP_ADMIN_EMAIL`, and `AUTH_BOOTSTRAP_ADMIN_PASSWORD`; extend the environment contract test accordingly.
  - `docs/configuracion.md`: document the new variables, their validation, and the bootstrap-admin procedure in Spanish.
  - `tests/infrastructure/`: update assertions that pin the phase-000-only environment variable set or the absence of `services/` only where this phase legitimately changes those facts; do not remove the 000 infrastructure tests.

### Out of scope for this plan

- Gateway routing and token verification by other services.
- Docker image/Compose service for the auth service. This plan defines the runnable FastAPI application and its run contract; containerization and startup orchestration belong to the deployment/integration branch. The existing `docker-compose.yml` remains limited to PostgreSQL so the 000 Compose contract is preserved.
- Frontend authentication screens.
- Password change/reset, email verification, refresh tokens, token revocation, account deletion, lockout, audit history.

## 3. Data model and schemas

### 3.1 Database schema (`auth_db`)

Single table `users`, owned by the existing `auth_service` role. All access goes through `AUTH_DB_USER`/`AUTH_DB_PASSWORD`; the service never uses `POSTGRES_USER`.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `GENERATED BY DEFAULT AS IDENTITY`, `PRIMARY KEY` | Auto-incremental integer per spec |
| `email` | `VARCHAR(254)` | `NOT NULL`, unique, `CHECK (email = lower(email))` | Stored normalized in lower case |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Encoded Argon2id hash including salt |
| `role` | `VARCHAR(20)` | `NOT NULL`, `CHECK (role IN ('admin', 'receptionist', 'patient', 'doctor'))` | Mirrors `Role` enum |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | `NOT NULL`, `DEFAULT now()` | Stored in UTC; exposed as `createdAt` ISO 8601 UTC |

Additional constraints/indexes:

- Unique constraint `uq_users_email` on `email` (creates a unique B-tree index). Case-insensitive uniqueness is achieved by mandatory lower-case normalization plus the check constraint.
- No index on `role` is required in this iteration because the only role query is the full admin set used by `SELECT ... FOR UPDATE`; the table is small.
- No `sessions`, `refresh_tokens`, or `revoked_tokens` table is created.

Alembic revision `0001_create_users_table` creates the table, identity, check constraints, and unique constraint. `downgrade()` drops the table. The physical database name `auth_db` is fixed by project convention and is not an environment variable.

### 3.2 Domain entity

`app/domain/entities/user.py`:

- `Role(StrEnum)`: `ADMIN = "admin"`, `RECEPTIONIST = "receptionist"`, `PATIENT = "patient"`, `DOCTOR = "doctor"`.
- `@dataclass class User` with fields:
  - `id: int | None`
  - `email: str`
  - `password_hash: str`
  - `role: Role`
  - `created_at: datetime | None`
- Invariants enforced in `__post_init__`:
  - `email` is non-empty, matches the email format, and equals its lower-case form.
  - `password_hash` is non-empty.
  - `role` is a `Role` member (not an arbitrary string).
  - `id` is positive when present; `created_at` is timezone-aware when present.
  - Persistence state is consistent: either both `id` and `created_at` are `None` (unsaved) or both are set (persisted).
- `change_role(new_role: Role) -> None`: validates that `new_role` is a `Role` member and updates the entity. It does not implement admin-actor rules; those are application-level.

The entity never receives or stores plain-text passwords. Password-policy enforcement belongs to the registration DTO because only the plain-text password is available at that boundary.

### 3.3 Pydantic DTOs (application layer)

All request/response DTOs use camelCase JSON aliases for response fields where the spec names them (`createdAt`, `accessToken`, `tokenType`, `expiresIn`), with `populate_by_name=True`. Request DTOs use `extra="forbid"` so unexpected fields are rejected.

**`application/dtos/user_dtos.py`**

- `RegisterUserInput`:
  - `email: EmailStr` — before-validation normalization: strip surrounding whitespace and lower-case; invalid format rejected with 422.
  - `password: str` — at least 8 characters, contains at least one letter and at least one number; no symbol requirement.
  - No `role` field; `extra="forbid"` makes any supplied role or unknown field a 422 validation error.
- `RegisterUserOutput` / `UserProfileOutput` (same public profile shape):
  - `id: int`
  - `email: str`
  - `role: Role`
  - `createdAt: datetime` (timezone-aware UTC)
- `UserSummaryOutput`:
  - `id: int`
  - `email: str`
  - `role: Role`
- `AssignRoleInput`:
  - `role: Role` — rejects values outside the four allowed roles with 422.

**`application/dtos/auth_dtos.py`**

- `LoginInput`:
  - `email: EmailStr` — same strip/lower normalization.
  - `password: str` — required, non-empty. Login does not re-apply the registration password policy; any provided password is compared against the stored hash so old accounts remain able to log in.
  - `extra="forbid"`.
- `LoginOutput`:
  - `accessToken: str`
  - `tokenType: Literal["bearer"]`
  - `expiresIn: int` — fixed `3600` seconds.

Validation error details returned to clients include only field path, error type, and message; never the submitted value, so plain-text passwords cannot leak through validation errors.

### 3.4 Uniform error response schema

Both handled domain exceptions and request validation errors are rendered as:

```json
{
  "error": {
    "code": "MACHINE_READABLE_CODE",
    "message": "Human-readable message",
    "details": [
      { "field": "password", "message": "Password must contain at least one number" }
    ]
  }
}
```

`details` is present (possibly empty) for validation errors and omitted or empty for other errors. Unhandled exceptions return `500` with generic `INTERNAL_ERROR` and never include stack traces, SQL, secrets, or hashes.

### 3.5 Configuration schema

`app/config.py`, built with `pydantic-settings`, reads from process environment (populated from the repository-root `.env` by the run environment). Secrets use `SecretStr` and must never be logged or included in `repr`.

| Variable | Required | Type / default | Validation |
|---|---|---|---|
| `AUTH_DB_USER` | Yes | `str` | Non-empty |
| `AUTH_DB_PASSWORD` | Yes | `SecretStr` | Non-empty; reject values starting with `change_me` |
| `AUTH_DB_HOST` | No | `str = "postgres"` | Non-empty |
| `AUTH_DB_PORT` | No | `int = 5432` | 1–65535 |
| `AUTH_JWT_SECRET` | Yes | `SecretStr` | At least 32 characters; reject values starting with `change_me` |
| `AUTH_BOOTSTRAP_ADMIN_EMAIL` | CLI only | `EmailStr` | Required only by bootstrap CLI; normalized like registration email |
| `AUTH_BOOTSTRAP_ADMIN_PASSWORD` | CLI only | `SecretStr` | Required only by bootstrap CLI; same password policy as registration; reject `change_me` placeholder |

Fixed constants, deliberately not environment-configurable:

- Database name: `auth_db`.
- JWT algorithm: `HS256`.
- Access-token lifetime: `60 minutes` (`timedelta(minutes=60)`); login response `expiresIn = 3600`.
- Registered-user default role: `patient`.

Derived SQLAlchemy URL: `postgresql+psycopg://{user}:{password}@{host}:{port}/auth_db` (password URL-encoded; never logged).

## 4. Interfaces, contracts, and signatures

### 4.1 Domain interfaces

```text
class UserRepository(ABC):
    def get_by_id(self, user_id: int) -> User | None
    def get_by_email(self, email: str) -> User | None
    def list_all(self) -> list[User]
    def add(self, user: User) -> User
    def save(self, user: User) -> User
    def count_users_with_role_for_update(self, role: Role) -> int

class PasswordHasher(ABC):
    def hash(self, password: str) -> str
    def verify(self, password_hash: str, password: str) -> bool

@dataclass(frozen=True)
class TokenPayload:
    user_id: int
    role: Role
    expires_at: datetime

class TokenService(ABC):
    def issue(self, user_id: int, role: Role) -> str
    def verify(self, token: str) -> TokenPayload
```

Repository contract details:

- `get_by_email` receives an already normalized email and matches exactly.
- `add` accepts a new `User` with `id=None`, `created_at=None`; it persists the row, lets PostgreSQL assign `id` and `created_at`, and returns the persisted entity. On unique-email violation it raises `DuplicateEmailException`; the session must be rolled back by the caller's transaction boundary.
- `save` accepts a persisted entity and updates the mutable columns (currently `role`); returns the saved entity. Missing target raises `UserNotFoundException`.
- `list_all` returns all users ordered by `id` ascending, with no pagination or filtering.
- `count_users_with_role_for_update` executes a `SELECT` over all rows with the given role using `FOR UPDATE`, locking those rows for the remainder of the transaction, and returns the count.

Domain exceptions (`app/domain/exceptions/`):

- `auth_exceptions.py`: `InvalidCredentialsException`, `InvalidTokenException`, `TokenExpiredException`, `ForbiddenException`.
- `user_exceptions.py`: `DuplicateEmailException`, `UserNotFoundException`, `SelfRoleChangeException`, `LastAdminProtectionException`.

### 4.2 Use-case signatures

```text
class RegisterUserUseCase:
    def __init__(self, user_repository: UserRepository, password_hasher: PasswordHasher)
    def execute(self, data: RegisterUserInput) -> UserProfileOutput

class LoginUserUseCase:
    def __init__(
        self,
        user_repository: UserRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
    )
    def execute(self, data: LoginInput) -> LoginOutput

class GetProfileUseCase:
    def __init__(self, user_repository: UserRepository)
    def execute(self, user_id: int) -> UserProfileOutput

class LogoutUseCase:
    def execute(self) -> None

class ListUsersUseCase:
    def __init__(self, user_repository: UserRepository)
    def execute(self) -> list[UserSummaryOutput]

class AssignRoleUseCase:
    def __init__(self, user_repository: UserRepository)
    def execute(
        self,
        target_user_id: int,
        new_role: Role,
        acting_user_id: int,
    ) -> UserSummaryOutput

class BootstrapAdminUseCase:
    def __init__(self, user_repository: UserRepository, password_hasher: PasswordHasher)
    def execute(self, email: str, password: str) -> UserProfileOutput
```

### 4.3 Infrastructure signatures

```text
class Argon2PasswordHasher(PasswordHasher):
    def __init__(self, time_cost: int = 3, memory_cost: int = 65536, parallelism: int = 4)

class JwtTokenService(TokenService):
    def __init__(self, secret: str, ttl: timedelta = timedelta(minutes=60))

class PostgresUserRepository(UserRepository):
    def __init__(self, session: Session)

def create_engine_and_session_factory(settings: Settings) -> tuple[Engine, sessionmaker[Session]]
```

`JwtTokenService` details:

- `issue` creates claims `sub` (stringified integer user id), `role` (role value), `iat`, and `exp = iat + 60 minutes`, signed with HS256.
- `verify` decodes only with `algorithms=["HS256"]` and requires `sub`, `role`, `iat`, and `exp`. It maps an expired signature to `TokenExpiredException`; any other decoding, signature, missing-claim, malformed-`sub`, or invalid-role error maps to `InvalidTokenException`.
- No refresh-token creation or revocation interface exists.

### 4.4 HTTP API contract

Service base path for business endpoints: `/api/v1/auth`. Responses are JSON; field names use camelCase. All protected endpoints expect `Authorization: Bearer <accessToken>`.

| # | Method & path | Auth | Request body | Success response | Error statuses |
|---|---|---|---|---|---|
| 1 | `POST /api/v1/auth/register` | Public | `{"email": "...", "password": "..."}` (extra fields forbidden) | `201` `{"id", "email", "role", "createdAt"}`; no token | `409 EMAIL_ALREADY_EXISTS`, `422 VALIDATION_ERROR` |
| 2 | `POST /api/v1/auth/login` | Public | `{"email": "...", "password": "..."}` | `200` `{"accessToken", "tokenType": "bearer", "expiresIn": 3600}` | `401 INVALID_CREDENTIALS` (generic), `422 VALIDATION_ERROR` |
| 3 | `GET /api/v1/auth/me` | Bearer, any role | none | `200` `{"id", "email", "role", "createdAt"}` from persisted account | `401` |
| 4 | `POST /api/v1/auth/logout` | Bearer, any role | none | `204 No Content` | `401` |
| 5 | `GET /api/v1/auth/users` | Bearer, `admin` only | none | `200` `[{"id", "email", "role"}]` for all users | `401`, `403 FORBIDDEN` |
| 6 | `PUT /api/v1/auth/users/{user_id}/role` | Bearer, `admin` only | `{"role": "admin"|"receptionist"|"patient"|"doctor"}` (extra fields forbidden) | `200` `{"id", "email", "role"}` (also for same-role idempotent call) | `401`, `403 FORBIDDEN`, `404 USER_NOT_FOUND`, `409 SELF_ROLE_CHANGE_NOT_ALLOWED`, `409 LAST_ADMIN_PROTECTED`, `422 VALIDATION_ERROR` |
| 7 | `GET /health` | Public (internal) | none | `200` `{"status": "ok"}` | — |

Status and error mapping:

| Condition | HTTP | Error code |
|---|---|---|
| Missing, malformed, invalid, or expired Bearer token | `401` | `INVALID_TOKEN` / `TOKEN_EXPIRED` / `UNAUTHENTICATED` |
| Login unknown email or wrong password | `401` | `INVALID_CREDENTIALS` with identical message `"Invalid email or password"` |
| Valid token but non-admin calls admin endpoint | `403` | `FORBIDDEN` |
| Registration duplicate email | `409` | `EMAIL_ALREADY_EXISTS` |
| Admin targets own account in role assignment | `409` | `SELF_ROLE_CHANGE_NOT_ALLOWED` |
| Assigning non-admin role to the only admin | `409` | `LAST_ADMIN_PROTECTED` |
| Admin role target user id not found | `404` | `USER_NOT_FOUND` |
| DTO validation failure (format, weak password, role field in registration, invalid role, extra fields) | `422` | `VALIDATION_ERROR` |
| Unhandled server error | `500` | `INTERNAL_ERROR` (generic message only) |

Authentication/authorization dependency signatures:

```text
bearer_scheme = HTTPBearer(auto_error=False)

def get_settings() -> Settings
def get_db_session(settings: Settings) -> Iterator[Session]   # begin, yield, commit on success, rollback on exception
def get_user_repository(session: Session) -> UserRepository
def get_password_hasher() -> PasswordHasher
def get_token_service(settings: Settings) -> TokenService
def get_current_token_payload(
    credentials: HTTPAuthorizationCredentials | None,
    token_service: TokenService,
) -> TokenPayload
def require_admin(payload: TokenPayload = Depends(get_current_token_payload)) -> TokenPayload
```

`get_current_token_payload` raises `InvalidTokenException` when credentials are absent or the scheme is not Bearer. `require_admin` raises `ForbiddenException` unless `payload.role == Role.ADMIN`. Authorization uses the role claim in the token, not the current database role, so a role change applies only to tokens issued at the next login.

### 4.5 Bootstrap admin CLI contract

Command, run from `services/auth` (or with `services/auth` on `PYTHONPATH`):

```text
python -m app.entrypoints.cli.bootstrap_admin
```

- Reads `AUTH_DB_*`, `AUTH_BOOTSTRAP_ADMIN_EMAIL`, and `AUTH_BOOTSTRAP_ADMIN_PASSWORD` from the environment (repository-root `.env` loaded by the run environment or settings).
- Reuses registration email normalization and password-policy validation for the admin credentials.
- Creates an `admin` account if the email is unused. If the email already belongs to an admin, exits successfully as an idempotent no-op. If the email belongs to a non-admin, fails without changing that account's role.
- Exit codes: `0` created or already-admin; `2` configuration/input validation error; `3` email already belongs to a non-admin; `1` unexpected/DB error. Never prints the password or hash.
- Not exposed through any HTTP route.

### 4.6 Migration and run contract

- Migrations: `alembic upgrade head` from `services/auth/` using the same `AUTH_DB_*` environment configuration (`migrations/env.py` resolves URL from `Settings`).
- Application entrypoint: `app.main:app` (FastAPI ASGI app). The service listens internally on port `8001` when containerized; this plan does not add a Compose service.
- Startup requires database reachability but does not run migrations or seed data automatically; migrations and admin bootstrap are explicit operator commands.

## 5. Main algorithms and pseudocode

### 5.1 Registration (UC-01, FR-01)

```text
register(data: RegisterUserInput):
    existing = user_repository.get_by_email(data.email)
    if existing is not None:
        raise DuplicateEmailException

    password_hash = password_hasher.hash(data.password)
    new_user = User(
        id=None,
        email=data.email,
        password_hash=password_hash,
        role=Role.PATIENT,
        created_at=None,
    )
    persisted = user_repository.add(new_user)   # DB may raise DuplicateEmailException on race
    return UserProfileOutput(
        id=persisted.id,
        email=persisted.email,
        role=persisted.role,
        createdAt=persisted.created_at,
    )
```

- `data.email` and `data.password` have already passed DTO validation (format, normalization, policy, extra-field rejection).
- No token is generated. Response is the public profile only.
- Transaction boundary commits after the use case returns; any `DuplicateEmailException` from a concurrent insert causes rollback and a 409 response.

### 5.2 Login and token issuance (UC-02, FR-02, FR-03)

```text
login(data: LoginInput):
    user = user_repository.get_by_email(data.email)
    if user is None:
        password_hasher.verify(DUMMY_ARGON2_HASH, data.password)  # equalize timing
        raise InvalidCredentialsException

    if not password_hasher.verify(user.password_hash, data.password):
        raise InvalidCredentialsException

    token = token_service.issue(user.id, user.role)
    return LoginOutput(
        accessToken=token,
        tokenType="bearer",
        expiresIn=3600,
    )
```

- Unknown email and wrong password raise the same exception type/message and never return a token.
- Each login calls `token_service.issue` independently; no session record is stored and earlier tokens remain valid. No lockout counter or attempt history is maintained.
- `DUMMY_ARGON2_HASH` is a valid precomputed Argon2id hash stored in the password-hasher infrastructure module, used only for timing equalization.

### 5.3 Token issue and verify (FR-03, FR-04)

```text
issue(user_id, role):
    now = current_utc_time()
    claims = {
        "sub": str(user_id),
        "role": role.value,
        "iat": now,
        "exp": now + 60 minutes,
    }
    return PyJWT.encode(claims, secret, algorithm="HS256")

verify(token):
    try:
        claims = PyJWT.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["sub", "role", "iat", "exp"]},
        )
    except ExpiredSignatureError:
        raise TokenExpiredException
    except InvalidTokenError:
        raise InvalidTokenException

    user_id = parse_positive_int(claims["sub"])
    role = parse_Role(claims["role"])
    if either fails:
        raise InvalidTokenException

    return TokenPayload(user_id=user_id, role=role, expires_at=claims["exp"])
```

### 5.4 Authentication and authorization dependencies (FR-04)

```text
get_current_token_payload(credentials, token_service):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise InvalidTokenException("Authentication required")
    return token_service.verify(credentials.credentials)

require_admin(payload):
    if payload.role != Role.ADMIN:
        raise ForbiddenException
    return payload
```

Dependency order for protected routes: transaction/session setup → Bearer extraction → token signature/expiry/claims validation → role guard (admin routes) → use case execution. Missing/invalid/expired tokens therefore always yield 401 before any 403 role check or business read.

### 5.5 Profile, logout, and admin user list (FR-05, FR-06, FR-07)

```text
get_profile(user_id):
    user = user_repository.get_by_id(user_id)
    if user is None:
        raise InvalidTokenException   # token subject no longer maps to an account
    return UserProfileOutput(user.id, user.email, user.role, user.created_at)

logout():
    return None   # router responds 204; no server-side state changes

list_users():
    users = user_repository.list_all()   # ordered by id ascending, complete, no pagination/filter
    return [UserSummaryOutput(u.id, u.email, u.role) for u in users]
```

Profile returns the persisted account role (current database value), while endpoint authorization still uses the token's role claim. Logout requires a valid token through the shared dependency and does not alter token validity.

### 5.6 Role assignment with idempotency and last-admin protection (FR-07)

Runs inside the request transaction so the row locks and update are atomic.

```text
assign_role(target_user_id, new_role, acting_user_id):
    if target_user_id == acting_user_id:
        raise SelfRoleChangeException

    # Serializes role changes by locking all current admin rows for this transaction.
    admin_count = user_repository.count_users_with_role_for_update(Role.ADMIN)

    target = user_repository.get_by_id(target_user_id)
    if target is None:
        raise UserNotFoundException

    if target.role == new_role:
        return UserSummaryOutput(target.id, target.email, target.role)  # idempotent success

    if target.role == Role.ADMIN and new_role != Role.ADMIN and admin_count <= 1:
        raise LastAdminProtectionException

    target.change_role(new_role)
    saved = user_repository.save(target)
    return UserSummaryOutput(saved.id, saved.email, saved.role)
```

- Locking every admin row (`SELECT ... WHERE role = 'admin' FOR UPDATE`) before reading the target serializes concurrent demotions of two different admins, preventing both from passing the count check simultaneously.
- Self-change is rejected before touching the target, including assigning the actor's current role to themselves.
- Assigning the same role to another user is a successful no-op (200) and still validates target existence and actor rules.
- Because the repository's transaction commits after the use case returns, a lock failure or DB error rolls back completely.

### 5.7 Admin bootstrap (FR-08)

```text
bootstrap_admin(email, password):
    existing = user_repository.get_by_email(email)
    if existing is not None:
        if existing.role == Role.ADMIN:
            return existing profile as idempotent success
        raise DuplicateEmailException   # non-admin account with this email

    password_hash = password_hasher.hash(password)
    candidate = User(
        id=None,
        email=email,
        password_hash=password_hash,
        role=Role.ADMIN,
        created_at=None,
    )
    persisted = user_repository.add(candidate)
    return profile of persisted
```

The CLI validates `AUTH_BOOTSTRAP_ADMIN_EMAIL`/`AUTH_BOOTSTRAP_ADMIN_PASSWORD` before opening a DB session, maps domain exceptions to the exit codes in section 4.5, and never prints credentials.

### 5.8 Request transaction boundary

```text
get_db_session(settings):
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
```

Repositories call `flush()`/`refresh()` where the returned entity must contain database-generated values, but do not commit. This keeps the HTTP transaction boundary and the row locks of role assignment consistent.

### 5.9 Argon2 hashing behavior

```text
hash(password):
    return argon2.PasswordHasher(...).hash(password)   # returns encoded argon2id string with random salt

verify(stored_hash, password):
    try:
        return argon2.PasswordHasher(...).verify(stored_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False
```

Argon2id is used with per-password random salts, so hashing the same password twice yields different stored values.

## 6. Key technical decisions and discarded alternatives

| Decision | Chosen approach | Discarded alternative | Rationale |
|---|---|---|---|
| Service placement | Dedicated `services/auth/` internal service using `auth_db` and Clean Architecture layers | Adding auth routes to a gateway or users service | Matches `AGENT.md`, service ownership of `auth_db`, and the project's planned microservice boundaries |
| JWT signing | HS256 with a shared `AUTH_JWT_SECRET` (minimum 32 chars, env-provided) | RS256/ES256 asymmetric keys | Only the auth service validates tokens in this iteration; symmetric signing avoids key-management and distribution work. Future gateway token verification can be revisited in its own plan |
| Token strategy | Stateless JWT access token only, 60-minute fixed TTL, no refresh token | Server-side sessions, refresh tokens, or token revocation list | Directly required by the spec; keeps logout stateless and multiple concurrent tokens trivial |
| Logout | Requires a valid token, returns 204, performs no server state change | Persisting revoked token identifiers until expiry | Explicitly out of scope per BR-17 and BR-31 |
| Authorization role source | Role claim embedded in the presented token | Looking up the current database role on every request | Matches BR-23 and enables stateless validation; the accepted consequence is that demoted admins keep access until their existing token expires |
| Profile role value | Return the persisted database role in `/me` | Return the role claim from the token | `/me` represents account data; authorization remains token-based. With an unchanged role there is no difference; after a change, account data is current while old tokens keep old permissions |
| Password hashing | Argon2id via `argon2-cffi` with random per-password salt | bcrypt, PBKDF2, plain SHA-256 | `AGENT.md` allows Argon2/bcrypt; Argon2id is the preferred modern password-hashing function and avoids bcrypt's 72-byte input limit |
| Role storage | `VARCHAR(20)` with domain `Role` `StrEnum` and database `CHECK` constraint | PostgreSQL native enum type | Easier migrations and simple SQLAlchemy mapping; allowed values remain enforced at both DTO and database layers |
| Email uniqueness | Store lower-case normalized email, unique constraint, `CHECK (email = lower(email))` | Case-sensitive uniqueness or `citext` extension | Deterministic behavior without database extensions; matches BR-03/BR-04 and works with plain B-tree indexes |
| User identifier | PostgreSQL identity integer column | UUID or application-generated sequence | Spec explicitly requires an auto-incremental integer id |
| Duplicate registration race | Pre-check plus DB unique constraint mapped to `DuplicateEmailException` | Pre-check only | The database constraint is authoritative under concurrent registrations |
| Last-admin concurrency | Lock all `admin` rows with `SELECT ... FOR UPDATE` at the start of role assignment | Counting admins without locks, or PostgreSQL advisory locks / `SERIALIZABLE` isolation | Row locks prevent the two-admin mutual-demotion race with minimal complexity and stay inside the request transaction |
| Role assignment method | `PUT /api/v1/auth/users/{user_id}/role` returning 200 with the user summary; same role = 200 idempotent no-op | `PATCH`, `POST /assign-role`, or returning 409 for same role | Role is a single replaceable value; PUT idempotency matches the clarified same-role behavior |
| Registration response | 201 with public profile, no token; separate login required | Register-and-login combined endpoint | Explicitly clarified in the spec; keeps registration and authentication flows separate |
| Registration role field | `extra="forbid"` on the registration DTO, yielding 422 validation error | Silently ignoring the field or allowing role selection | Matches BR-07 and clarified B-04 behavior; avoids ambiguity |
| Admin bootstrap | Idempotent CLI command reading env credentials and reusing the registration validators | First registered user becomes admin, startup seeding, or a migration containing a password hash | Keeps admin creation out of the public HTTP flow, avoids secrets in migrations, and allows deliberate, auditable provisioning |
| Transaction boundary | Request-scoped SQLAlchemy synchronous session; commit on success, rollback on exception | Committing inside repositories or use cases | Keeps repositories persistence-focused, preserves atomic locking in role assignment, and aligns with AGENT's synchronous SQLAlchemy stack |
| API DTO naming | camelCase JSON fields (including `createdAt`) with Python snake_case fields | snake_case JSON everywhere | Matches the spec's `createdAt` contract and the project's camelCase frontend convention |
| Error handling | Uniform JSON error envelope with stable codes and sanitized validation details | FastAPI default `detail` errors and raw Pydantic error payloads | Produces one client contract and prevents echoing plain-text passwords in validation responses |
| User list | Return all users ordered by id, no pagination or filters | Pagination/filter parameters in this iteration | Agreed clarification; keeps API surface minimal |
| Test doubles vs integration | Unit/API tests use in-memory fakes and dependency overrides; real PostgreSQL only in integration-marked tests | Requiring PostgreSQL for every test or testing only through HTTP with a live database | Keeps the default test suite fast and fully runnable without Docker while retaining real constraint/locking tests |
| Deployment | Runnable FastAPI app with env contract; Compose and gateway wiring deferred | Adding an auth service to the shared Compose file now | Preserves the 000 Compose contract and the documented activation order; deployment integration is a separate step |

## 7. Test strategy

### 7.1 Unit tests (default run, no Docker required)

Location: `tests/auth/unit/`. Configure the root `pyproject.toml` so `tests/auth` is discovered and `services/auth` is on pytest's `pythonpath` (the auth tests import `app.*` from that service).

**Domain entity — `test_user_entity.py`**
- Valid persisted and unsaved `User` instances are accepted.
- Rejects invalid/unnormalized email, empty password hash, non-`Role` role, non-positive id, naive `created_at`, and mismatched id/`created_at` persistence state.
- `change_role` accepts each valid role and rejects arbitrary strings.

**DTO validation — `test_dtos.py`**
- Registration normalizes email to lower case (W-02) and rejects invalid email formats (B-02).
- Passwords shorter than 8, letter-only, number-only, or symbol-only variants are rejected; valid 8+ with letter and number accepted (B-03).
- Registration payload containing `role` or any extra field is rejected (B-04).
- Login DTO normalizes email and does not enforce registration password complexity.
- `AssignRoleInput` accepts only the four roles and rejects others (B-14 request validation).
- `createdAt`, `accessToken`, `tokenType`, and `expiresIn` serialize with the expected camelCase aliases.

**Use cases with in-memory fakes**
- Fake `UserRepository` implements the abstract contract, including configurable `count_users_with_role_for_update`, duplicate-email simulation, and call recording. Fake `PasswordHasher` and fake `TokenService` are deterministic.
- Registration: creates `patient` with hashed password, returns no token, rejects duplicate normalized email, rejects race-equivalent repository duplicate (B-01, W-01).
- Login: valid credentials issue token and report `expiresIn=3600` (W-03, W-04); unknown email and wrong password raise the identical `InvalidCredentialsException` (B-05, B-06); repeated failures still allow later success (B-07); each login calls `issue` producing independent tokens (W-05).
- Profile: maps persisted user to public fields, omits hash; missing user raises `InvalidTokenException` (W-06).
- Logout: returns without side effects; token validity is untouched (W-07).
- List users: returns complete ordered summaries with no hash (W-08).
- Assign role: successful role changes (W-09, W-11), self-change rejected (B-12), last-admin rejection (B-13), non-existent target (B-15), invalid role is stopped by DTO validation (B-14), same role is idempotent no-op (W-13), demoting one of two admins succeeds (W-12), and `count_users_with_role_for_update` is invoked before target mutation.
- Bootstrap admin: creates admin, idempotent when admin exists, fails when email belongs to non-admin, never exposes password.

**Infrastructure units**
- `test_argon2_password_hasher.py`: hash/verify success, wrong-password false, malformed hash false, two hashes of the same password differ (random salt).
- `test_jwt_token_service.py`: issued token decodes with expected `sub`, `role`, `iat`, `exp = iat + 60m`; role/user id mapping; tampered token, wrong secret, malformed token, missing claims, invalid role, and non-integer `sub` yield `InvalidTokenException`; past `exp` yields `TokenExpiredException` (B-10 equivalent).
- `test_settings.py`: valid env loads; missing required vars fail; short or placeholder `AUTH_JWT_SECRET` fails; placeholder `AUTH_DB_PASSWORD` fails; defaults for host/port; secrets never appear in `repr`.

**API contract tests (ASGI app with dependency overrides)**
- Override repository/hasher/token dependencies with fakes; use FastAPI/httpx `TestClient`.
- Register 201 shape/status; duplicate 409; role field 422; no token in response (W-01, B-01..B-04).
- Login 200 shape (`accessToken`, `tokenType`, `expiresIn`, 60-minute TTL asserted via token service); invalid credentials 401 identical message (W-03, B-05, B-06).
- Missing, malformed, tampered, or expired token on `/me`, `/logout`, `/users`, and role endpoint all return 401 with uniform envelope and no sensitive data (B-08..B-10, B-16, B-17).
- Non-admin tokens (`patient`, `receptionist`, `doctor`) on admin endpoints return 403 (B-11).
- `/me` returns exactly `id`, `email`, `role`, `createdAt`; asserts response body contains no password/hash keys (W-06).
- Logout with valid token returns 204 and does not affect a subsequent `/me` call with the same token (W-07).
- Admin list 200 shape, no credential keys, complete list (W-08).
- Role assignment 200 for new role and same role; 409 self-change, 409 last admin, 404 missing target; 422 invalid role/extra fields; response has only summary fields (W-09..W-13, B-12..B-15).
- Validation errors never include submitted password values; unhandled exception maps to 500 generic error with no stack trace.

### 7.2 Contract tests

- Extend `tests/infrastructure/test_environment_contract.py` for the new root `.env.example` entries: `AUTH_JWT_SECRET` and `AUTH_BOOTSTRAP_ADMIN_PASSWORD` are placeholders starting with `change_me_`; `AUTH_BOOTSTRAP_ADMIN_EMAIL` is a non-secret default; all pre-existing variables keep their contract.
- Update documentation contract assertions only where the new phase legitimately changes phase-000 statements (for example, services now exist); retain the 000 infrastructure contracts that remain true (no host-published PostgreSQL port, volume preservation, activation order).
- Settings contract test ensures every auth variable documented in `docs/configuracion.md` is present in `.env.example` and validated by `Settings`/`BootstrapAdminSettings`.

### 7.3 Integration tests (marked `integration`, require Docker)

Location: `tests/auth/integration/`. Use a disposable PostgreSQL Compose project or disposable container reachable from test code on a loopback-only ephemeral port; never touch the project's normal `postgres_data` volume or the shared Compose project. Run `alembic upgrade head` before repository/API tests and clean up the test container/volume after. Skip the suite when Docker is unavailable.

- **Migrations (`test_migrations.py`)**: upgrade creates `users` with identity primary key, unique email constraint, lower-case email check, role check, and `TIMESTAMPTZ` `created_at`; downgrade removes the table.
- **Repository (`test_postgres_user_repository.py`)**:
  - `add` returns persisted user with generated positive integer id and UTC `created_at`; sequential inserts increment id.
  - Unique constraint rejects case-normalized duplicate and surfaces `DuplicateEmailException` (B-01).
  - `get_by_email`/`get_by_id`/`list_all` ordering and mapping; `save` updates role; missing target raises `UserNotFoundException`.
  - `count_users_with_role_for_update` locks admin rows (verified inside concurrent transactions).
- **Full API flow (`test_auth_flow_api.py`)**: app wired to real repository/session over the test database. Covers: register → login → profile → admin list → role change → re-login gets new role while pre-change token still reports old role (W-09, W-10) → logout 204 and token still works (W-07) → admin cannot self-demote (B-12) → last admin protected (B-13) → same-role update idempotent (W-13).
- **Role-change concurrency (`test_role_change_concurrency.py`)**: two admin sessions concurrently attempt to demote each other. At most one succeeds; the other receives `LAST_ADMIN_PROTECTED`; at least one admin remains after both transactions finish.
- **Bootstrap CLI integration**: run against the test database to create admin, rerun idempotently, verify non-admin email conflict exits 3 without role change.

### 7.4 Quality gates and definition of done

- `pytest` (unit + API unit-level) passes without Docker or PostgreSQL.
- `pytest -m integration` passes when Docker is available.
- Ruff check and format verification pass on `services/auth` and tests.
- Alembic migration upgrades cleanly on a fresh test database.
- No response or log contains `password_hash`, plain-text passwords, `AUTH_JWT_SECRET`, or `AUTH_DB_PASSWORD`.
- All spec scenarios (W-01..W-13, B-01..B-17) are covered by at least one automated test; the traceability table in section 1 and scenario-named tests keep the mapping explicit.
- Existing infrastructure tests pass after the documented contract updates.
