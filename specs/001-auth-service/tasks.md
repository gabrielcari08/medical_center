# Tasks: User Authentication and Authorization

## Execution rules

- Implement tasks in the numbered order; a task must not start until its dependencies are complete.
- Each task is sized for approximately 20-30 minutes.
- Functional requirement identifiers (`FR-*`) refer to the mapping in `specs/001-auth-service/plan.md`.
- Follow the layer rules in `AGENT.md`: identifiers in English, comments/docstrings in Spanish, no framework imports in the domain layer, no primitive validation in use cases.
- Run tests from the repository root unless a command explicitly says to run from `services/auth`.
- Integration tests (`-m integration`) require Docker and must never touch the normal `medical-center` Compose project or its `postgres_data` volume.
- Never log, return, or hardcode secrets, plain-text passwords, or password hashes.

## T01 — Declare auth-service dependencies and pytest paths

- **Estimate:** 20 minutes
- **Functional requirements covered:** Support for FR-01 to FR-08
- **Files to create/modify:** `pyproject.toml`
- **Depends on:** None

- [x] Declare runtime dependencies: `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pyjwt`, `argon2-cffi`, `email-validator`.
- [x] Declare test/dev dependencies: `pytest`, `httpx`, `ruff`.
- [x] Add `tests/auth` to pytest `testpaths` while keeping `tests/infrastructure`.
- [x] Add `services/auth` to pytest `pythonpath` alongside `.`.
- [x] Keep the existing `integration` marker and Ruff configuration.
- [x] Install the declared dependencies into the active environment.

**Done when:** `python -c "import tomllib; tomllib.load(open('pyproject.toml', 'rb'))"` exits with code `0`, `pytest --markers` lists `integration`, and `python -c "import fastapi, pydantic_settings, sqlalchemy, alembic, psycopg, jwt, argon2, httpx"` exits with code `0`.

## T02 — Extend environment template for auth service and update its contract test

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-01 to FR-08 (configuration), FR-08
- **Files to create/modify:** `.env.example`, `tests/infrastructure/test_environment_contract.py`
- **Depends on:** None

- [x] Add `AUTH_JWT_SECRET` with a `change_me_...` placeholder of at least 32 characters.
- [x] Add `AUTH_BOOTSTRAP_ADMIN_EMAIL` with a non-secret default (for example `admin@medical-center.local`).
- [x] Add `AUTH_BOOTSTRAP_ADMIN_PASSWORD` with a `change_me_...` placeholder.
- [x] Keep the existing nine database/administrator variables unchanged.
- [x] Update the environment contract test expected variable set, secret list, and non-secret defaults.
- [x] Do not add real secrets to any tracked file.

**Done when:** `pytest tests/infrastructure/test_environment_contract.py -q` passes.

## T03 — Implement `Role` enum and `User` domain entity

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-06, FR-07
- **Files to create/modify:** `services/auth/app/__init__.py`, `services/auth/app/domain/__init__.py`, `services/auth/app/domain/entities/__init__.py`, `services/auth/app/domain/entities/user.py`, `tests/auth/unit/domain/test_user_entity.py`
- **Depends on:** T01

- [x] Create `Role` as a `StrEnum` with `admin`, `receptionist`, `patient`, `doctor`.
- [x] Create the `User` dataclass with `id`, `email`, `password_hash`, `role`, `created_at`.
- [x] Enforce invariants in `__post_init__`: non-empty valid lower-case email, non-empty hash, valid `Role`, positive id when present, timezone-aware `created_at` when present, and both `id`/`created_at` either unset (unsaved) or set (persisted).
- [x] Implement `change_role(new_role)` validating that the new role is a `Role` member.
- [x] Do not import Pydantic, FastAPI, SQLAlchemy, PyJWT, or Argon2 in the entity.
- [x] Add unit tests for valid persisted/unsaved users, every invariant violation, and `change_role`.

**Done when:** `pytest tests/auth/unit/domain/test_user_entity.py -q` passes.

## T04 — Define domain abstractions and domain exceptions

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01 to FR-08 (domain contracts)
- **Files to create/modify:** `services/auth/app/domain/repositories/__init__.py`, `services/auth/app/domain/repositories/user_repository.py`, `services/auth/app/domain/services/__init__.py`, `services/auth/app/domain/services/password_hasher.py`, `services/auth/app/domain/services/token_service.py`, `services/auth/app/domain/exceptions/__init__.py`, `services/auth/app/domain/exceptions/auth_exceptions.py`, `services/auth/app/domain/exceptions/user_exceptions.py`, `tests/auth/unit/domain/test_domain_contracts.py`
- **Depends on:** T03

- [x] Define `UserRepository` abstract methods: `get_by_id`, `get_by_email`, `list_all`, `add`, `save`, `count_users_with_role_for_update`.
- [x] Define `PasswordHasher` abstract methods: `hash`, `verify`.
- [x] Define `TokenPayload` frozen dataclass with `user_id`, `role`, `expires_at`.
- [x] Define `TokenService` abstract methods: `issue`, `verify`.
- [x] Define `auth_exceptions.py`: `InvalidCredentialsException`, `InvalidTokenException`, `TokenExpiredException`, `ForbiddenException`.
- [x] Define `user_exceptions.py`: `DuplicateEmailException`, `UserNotFoundException`, `SelfRoleChangeException`, `LastAdminProtectionException`.
- [x] Add tests that abstract classes cannot be instantiated and exception classes are distinct domain exceptions.

**Done when:** `pytest tests/auth/unit/domain/test_domain_contracts.py -q` passes.

## T05 — Implement Pydantic DTOs for auth and user operations

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-03, FR-06, FR-07
- **Files to create/modify:** `services/auth/app/application/__init__.py`, `services/auth/app/application/dtos/__init__.py`, `services/auth/app/application/dtos/user_dtos.py`, `services/auth/app/application/dtos/auth_dtos.py`, `tests/auth/unit/application/test_dtos.py`
- **Depends on:** T01, T03

- [x] Create `RegisterUserInput` with normalized email (strip + lower-case before `EmailStr` validation), password policy (at least 8 characters, one letter, one number), and `extra="forbid"`.
- [x] Ensure a `role` field in `RegisterUserInput` is rejected as an extra field.
- [x] Create `LoginInput` with normalized email and non-empty password; login must not re-apply the registration password complexity policy.
- [x] Create `UserProfileOutput`/`RegisterUserOutput` with `id`, `email`, `role`, `createdAt`.
- [x] Create `UserSummaryOutput` with `id`, `email`, `role`.
- [x] Create `AssignRoleInput` accepting only `Role` values with `extra="forbid"`.
- [x] Create `LoginOutput` with `accessToken`, `tokenType="bearer"`, `expiresIn=3600` using camelCase aliases.
- [x] Add unit tests for normalization, policy failures, role rejection in registration, valid/invalid roles, extra fields, and camelCase serialization.

**Done when:** `pytest tests/auth/unit/application/test_dtos.py -q` passes.

## T06 — Implement auth settings and bootstrap settings

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01 to FR-08 (configuration), FR-08
- **Files to create/modify:** `services/auth/app/config.py`, `tests/auth/unit/infrastructure/test_settings.py`
- **Depends on:** T01, T02

- [x] Implement `Settings` with `AUTH_DB_USER`, `AUTH_DB_PASSWORD`, `AUTH_DB_HOST="postgres"`, `AUTH_DB_PORT=5432`, and `AUTH_JWT_SECRET`.
- [x] Use `SecretStr` for secret fields and ensure secrets are excluded from `repr`.
- [x] Reject missing values, placeholder secrets starting with `change_me`, JWT secrets shorter than 32 characters, and invalid ports.
- [x] Keep database name `auth_db`, HS256 algorithm, 60-minute token TTL, and default role `patient` as fixed constants/values, not environment variables.
- [x] Provide a derived SQLAlchemy URL using `postgresql+psycopg` without logging it.
- [x] Implement `BootstrapAdminSettings` requiring `AUTH_BOOTSTRAP_ADMIN_EMAIL` and `AUTH_BOOTSTRAP_ADMIN_PASSWORD` only when explicitly built by the CLI.
- [x] Add unit tests for valid settings, every validation failure, defaults, and secret redaction.

**Done when:** `pytest tests/auth/unit/infrastructure/test_settings.py -q` passes.

## T07 — Implement Argon2id password hasher

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-02
- **Files to create/modify:** `services/auth/app/infrastructure/__init__.py`, `services/auth/app/infrastructure/services/__init__.py`, `services/auth/app/infrastructure/services/argon2_password_hasher.py`, `tests/auth/unit/infrastructure/test_argon2_password_hasher.py`
- **Depends on:** T01, T04

- [x] Implement `Argon2PasswordHasher(PasswordHasher)` using `argon2-cffi` Argon2id with random salts.
- [x] Return `False` from `verify` for wrong passwords and malformed hashes instead of raising.
- [x] Include a precomputed valid dummy Argon2id hash constant for login timing equalization.
- [x] Add unit tests for hash/verify success, wrong password, malformed hash, and different hashes for the same password.

**Done when:** `pytest tests/auth/unit/infrastructure/test_argon2_password_hasher.py -q` passes.

## T08 — Implement JWT token service

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-03, FR-04
- **Files to create/modify:** `services/auth/app/infrastructure/services/jwt_token_service.py`, `tests/auth/unit/infrastructure/test_jwt_token_service.py`
- **Depends on:** T01, T04

- [x] Implement `JwtTokenService(TokenService)` using PyJWT with HS256 and a 60-minute TTL.
- [x] Issue claims `sub` (string integer user id), `role`, `iat`, and `exp`.
- [x] Verify using only `algorithms=["HS256"]` and require `sub`, `role`, `iat`, and `exp`.
- [x] Map expired tokens to `TokenExpiredException`; map invalid signature, malformed tokens, missing claims, invalid role values, and invalid `sub` to `InvalidTokenException`.
- [x] Do not implement refresh tokens or revocation.
- [x] Add unit tests for issued claims/TTL, valid verification, expired token, tampered token, wrong secret, missing claims, invalid role, and non-integer `sub`.

**Done when:** `pytest tests/auth/unit/infrastructure/test_jwt_token_service.py -q` passes.

## T09 — Implement `RegisterUserUseCase` with shared unit-test fakes

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01
- **Files to create/modify:** `services/auth/app/application/use_cases/__init__.py`, `services/auth/app/application/use_cases/user/__init__.py`, `services/auth/app/application/use_cases/user/register_user_use_case.py`, `tests/auth/conftest.py`, `tests/auth/unit/application/test_register_user_use_case.py`
- **Depends on:** T03, T04, T05, T07

- [x] Implement the in-memory fake `UserRepository`, fake `PasswordHasher`, and fake `TokenService` fixtures in `tests/auth/conftest.py`.
- [x] Implement `RegisterUserUseCase` using constructor-injected `UserRepository` and `PasswordHasher`.
- [x] Check duplicate email before hashing/persisting and raise `DuplicateEmailException`.
- [x] Persist the new account with default role `patient`; catch race-equivalent duplicate from `repository.add`.
- [x] Return a public profile DTO without credentials or token.
- [x] Add unit tests for successful registration, normalized duplicate rejection, repository duplicate translation, and no token in output.

**Done when:** `pytest tests/auth/unit/application/test_register_user_use_case.py -q` passes.

## T10 — Implement `LoginUserUseCase`

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-02, FR-03
- **Files to create/modify:** `services/auth/app/application/use_cases/user/login_user_use_case.py`, `tests/auth/unit/application/test_login_user_use_case.py`
- **Depends on:** T05, T07, T08, T09

- [x] Look up the user by normalized email.
- [x] For unknown email, verify against the dummy Argon2 hash and raise `InvalidCredentialsException`.
- [x] For wrong password, raise the same `InvalidCredentialsException` with the same message as unknown email.
- [x] On success, issue a token with the user id and current role and return `LoginOutput` with `expiresIn=3600`.
- [x] Do not implement lockout or attempt counters.
- [x] Add unit tests for valid login, unknown email, wrong password, identical error behavior, repeated failures followed by success, and independent tokens on consecutive logins.

**Done when:** `pytest tests/auth/unit/application/test_login_user_use_case.py -q` passes.

## T11 — Implement profile, logout, and list-users use cases

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-05, FR-06, FR-07
- **Files to create/modify:** `services/auth/app/application/use_cases/user/get_profile_use_case.py`, `services/auth/app/application/use_cases/user/logout_use_case.py`, `services/auth/app/application/use_cases/user/list_users_use_case.py`, `tests/auth/unit/application/test_profile_logout_list_use_cases.py`
- **Depends on:** T05, T09

- [x] Implement `GetProfileUseCase` mapping the persisted account to `UserProfileOutput`; raise `InvalidTokenException` if the token subject no longer exists.
- [x] Implement `LogoutUseCase` with no state change.
- [x] Implement `ListUsersUseCase` returning all users as summaries ordered by id, with no pagination or filters.
- [x] Add unit tests asserting profile fields and absence of password data, empty logout behavior, missing-user profile rejection, and complete ordered summary list.

**Done when:** `pytest tests/auth/unit/application/test_profile_logout_list_use_cases.py -q` passes.

## T12 — Implement `AssignRoleUseCase`

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-04, FR-07
- **Files to create/modify:** `services/auth/app/application/use_cases/user/assign_role_use_case.py`, `tests/auth/unit/application/test_assign_role_use_case.py`
- **Depends on:** T03, T05, T09

- [x] Reject self-role changes before target lookup with `SelfRoleChangeException`.
- [x] Lock and count admin rows through `count_users_with_role_for_update(Role.ADMIN)` before evaluating the target role.
- [x] Raise `UserNotFoundException` when the target id does not exist.
- [x] Treat assigning the same role as a successful idempotent no-op returning the user summary.
- [x] Reject demoting the only remaining admin with `LastAdminProtectionException`.
- [x] Apply `target.change_role(new_role)` and persist through `repository.save`.
- [x] Add unit tests for all well/bad role scenarios, call ordering (lock before save), idempotency, and protection of the last admin.

**Done when:** `pytest tests/auth/unit/application/test_assign_role_use_case.py -q` passes.

## T13 — Implement `BootstrapAdminUseCase`

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-08
- **Files to create/modify:** `services/auth/app/application/use_cases/user/bootstrap_admin_use_case.py`, `tests/auth/unit/application/test_bootstrap_admin_use_case.py`
- **Depends on:** T05, T07, T09

- [x] If the email is unused, hash the password and create a user with role `admin`.
- [x] If the email belongs to an existing admin, return that account as an idempotent success.
- [x] If the email belongs to a non-admin account, raise `DuplicateEmailException` without changing its role.
- [x] Add unit tests for creation, idempotent existing admin, and non-admin email conflict.

**Done when:** `pytest tests/auth/unit/application/test_bootstrap_admin_use_case.py -q` passes.

## T14 — Implement SQLAlchemy base and `UserModel`

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-07
- **Files to create/modify:** `services/auth/app/infrastructure/db/__init__.py`, `services/auth/app/infrastructure/db/base.py`, `services/auth/app/infrastructure/db/models/__init__.py`, `services/auth/app/infrastructure/db/models/user_model.py`, `tests/auth/unit/infrastructure/test_user_model.py`
- **Depends on:** T01, T03

- [x] Create the SQLAlchemy 2.0 declarative `Base`.
- [x] Map the `users` table with `id` integer identity primary key, `email` `VARCHAR(254)` unique and non-null, `password_hash` `VARCHAR(255)` non-null, `role` `VARCHAR(20)` non-null, and `created_at` `TIMESTAMPTZ` non-null with server default `now()`.
- [x] Add constraints `uq_users_email`, `ck_users_email_normalized` (`email = lower(email)`), and `ck_users_role` allowing only the four roles.
- [x] Add unit tests (no database) asserting table name, columns, nullability, types, and constraint names/expressions.

**Done when:** `pytest tests/auth/unit/infrastructure/test_user_model.py -q` passes.

## T15 — Implement settings-driven engine and session factory

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-07
- **Files to create/modify:** `services/auth/app/infrastructure/db/session.py`, `tests/auth/unit/infrastructure/test_session.py`
- **Depends on:** T06, T14

- [x] Implement `create_engine_and_session_factory(settings)` using synchronous SQLAlchemy and `postgresql+psycopg`.
- [x] Use `pool_pre_ping=True` and a session factory returning `Session` instances.
- [x] Never log or include the database password in errors or `repr`.
- [x] Add unit tests constructing the engine (without connecting) and asserting dialect, database name `auth_db`, and session factory creation.

**Done when:** `pytest tests/auth/unit/infrastructure/test_session.py -q` passes.

## T16 — Configure Alembic and create the initial `users` migration

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01
- **Files to create/modify:** `services/auth/alembic.ini`, `services/auth/migrations/env.py`, `services/auth/migrations/script.py.mako`, `services/auth/migrations/versions/0001_create_users_table.py`
- **Depends on:** T14, T15

- [x] Configure Alembic to resolve the database URL from `Settings` and target `Base.metadata`.
- [x] Implement online and offline migration modes.
- [x] Create revision `0001_create_users_table` with identity primary key, unique email constraint, lower-case email check, role check, and timezone-aware `created_at`.
- [x] Implement `downgrade` by dropping the table.
- [x] Do not insert seed or admin data in the migration.

**Done when:** running from `services/auth` with required `AUTH_*` environment variables set, `alembic heads` reports a single head `0001`, and `alembic upgrade head --sql` exits with code `0` and outputs `CREATE TABLE users` with the expected constraints (no database connection required).

## T17 — Build isolated integration-test harness and migration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** Support for FR-01 to FR-08
- **Files to create/modify:** `tests/auth/integration/conftest.py`, `tests/auth/integration/test_migrations.py`
- **Depends on:** T01, T15, T16

- [x] Start a disposable PostgreSQL container for integration tests (via Docker Compose or Docker CLI) with a loopback-only ephemeral port, a dedicated project/container name, and a generated test password file; never touch the normal `medical-center` project or its volume.
- [x] Provide fixtures for the test database URL, engine, session factory, and migration execution (`alembic upgrade head`), cleaning up containers/volumes after the session.
- [x] Skip integration tests when Docker is not available, without masking test failures when Docker is present.
- [x] Add `test_migrations.py` asserting upgrade creates `users` with identity id, unique email, lower-case email check, role check, and timestamptz `created_at`; assert downgrade drops the table.
- [x] Never print database passwords in fixture errors or logs.

**Done when:** `pytest -m integration tests/auth/integration/test_migrations.py -q` passes when Docker is available and makes no changes to the normal `medical-center` project.

## T18 — Implement `PostgresUserRepository` read methods with integration tests

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-02, FR-06, FR-07
- **Files to create/modify:** `services/auth/app/infrastructure/repositories/__init__.py`, `services/auth/app/infrastructure/repositories/postgres_user_repository.py`, `tests/auth/integration/test_postgres_user_repository.py`
- **Depends on:** T04, T17

- [x] Implement `get_by_id`, `get_by_email`, and `list_all` mapping ORM models to `User` domain entities.
- [x] `list_all` orders by `id` ascending with no pagination or filtering.
- [x] Add integration tests seeding rows via the ORM model/session and asserting correct entity mapping, lookup by id and normalized email, missing returns `None`, and ordered complete list.

**Done when:** `pytest -m integration tests/auth/integration/test_postgres_user_repository.py -q -k "get or list"` passes when Docker is available.

## T19 — Implement `PostgresUserRepository` write methods and duplicate handling

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-07
- **Files to create/modify:** `services/auth/app/infrastructure/repositories/postgres_user_repository.py`, `tests/auth/integration/test_postgres_user_repository.py`
- **Depends on:** T18

- [x] Implement `add`: persist unsaved `User`, let PostgreSQL assign `id` and `created_at`, return the persisted entity.
- [x] Catch unique-email violations and raise `DuplicateEmailException`; ensure the session is left for the caller's rollback.
- [x] Implement `save`: update the persisted user's mutable `role`, return updated entity, and raise `UserNotFoundException` when the id is missing.
- [x] Add integration tests for id generation, `created_at` UTC persistence, duplicate email translation, role updates, and missing-target save.

**Done when:** `pytest -m integration tests/auth/integration/test_postgres_user_repository.py -q -k "add or save or duplicate"` passes when Docker is available.

## T20 — Implement and test `count_users_with_role_for_update`

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-07
- **Files to create/modify:** `services/auth/app/infrastructure/repositories/postgres_user_repository.py`, `tests/auth/integration/test_postgres_user_repository.py`
- **Depends on:** T19

- [x] Implement `count_users_with_role_for_update(role)` as a `SELECT` over rows of that role with `FOR UPDATE`, returning the row count.
- [x] Ensure it participates in the caller's current transaction and does not commit.
- [x] Add integration tests for counts of zero, one, and multiple admins and for non-admin role counts.
- [ ] Concurrency behavior of the lock is verified by T28.

**Done when:** `pytest -m integration tests/auth/integration/test_postgres_user_repository.py -q -k "count"` passes when Docker is available.

## T21 — Create FastAPI app skeleton, health endpoint, and uniform error handlers

- **Estimate:** 30 minutes
- **Functional requirements covered:** Error contract for FR-01 to FR-08
- **Files to create/modify:** `services/auth/app/main.py`, `services/auth/app/entrypoints/__init__.py`, `services/auth/app/entrypoints/api/__init__.py`, `services/auth/app/entrypoints/api/v1/__init__.py`, `services/auth/app/entrypoints/api/v1/error_handlers.py`, `tests/auth/unit/api/test_error_handlers.py`
- **Depends on:** T01, T04, T05

- [ ] Create the FastAPI application factory in `main.py` and register `/health` returning `200 {"status": "ok"}`.
- [ ] Implement uniform error envelope `{"error": {"code", "message", "details"}}`.
- [ ] Map: `DuplicateEmailException` → 409 `EMAIL_ALREADY_EXISTS`; `InvalidCredentialsException` → 401 `INVALID_CREDENTIALS`; `InvalidTokenException` → 401 `INVALID_TOKEN`/`UNAUTHENTICATED`; `TokenExpiredException` → 401 `TOKEN_EXPIRED`; `ForbiddenException` → 403 `FORBIDDEN`; `SelfRoleChangeException` → 409 `SELF_ROLE_CHANGE_NOT_ALLOWED`; `LastAdminProtectionException` → 409 `LAST_ADMIN_PROTECTED`; `UserNotFoundException` → 404 `USER_NOT_FOUND`.
- [ ] Map request validation errors to 422 `VALIDATION_ERROR` including only field path, type, and message — never the submitted value.
- [ ] Map unhandled exceptions to generic 500 `INTERNAL_ERROR` without stack traces or secrets.
- [ ] Add unit/API tests for health and every error mapping, including a password canary absent from validation errors.

**Done when:** `pytest tests/auth/unit/api/test_error_handlers.py -q` passes.

## T22 — Implement dependency injection, Bearer authentication, and admin guard

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-04, FR-06, FR-07
- **Files to create/modify:** `services/auth/app/entrypoints/api/v1/dependencies.py`, `tests/auth/unit/api/test_dependencies.py`
- **Depends on:** T06, T07, T08, T09, T10, T11, T12, T13, T21

- [ ] Implement settings, per-request DB session (begin/commit/rollback/close), repository, password hasher, token service, and use-case provider dependencies.
- [ ] Implement `get_current_token_payload` using `HTTPBearer(auto_error=False)`: missing credentials or non-Bearer scheme → `InvalidTokenException`; otherwise verify via `TokenService`.
- [ ] Implement `require_admin` raising `ForbiddenException` when the token role is not `admin`.
- [ ] Authorization must use the token role claim, not the database role.
- [ ] Add unit tests for missing/malformed/invalid/expired credentials, valid token payload extraction, admin acceptance, and non-admin rejection (patient, receptionist, doctor).

**Done when:** `pytest tests/auth/unit/api/test_dependencies.py -q` passes.

## T23 — Implement register and login endpoints with API tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-03
- **Files to create/modify:** `services/auth/app/entrypoints/api/v1/routes/__init__.py`, `services/auth/app/entrypoints/api/v1/routes/auth_router.py`, `services/auth/app/main.py`, `tests/auth/unit/api/test_auth_api.py`
- **Depends on:** T05, T09, T10, T21, T22

- [ ] Add `POST /api/v1/auth/register` returning `201` with `id`, `email`, `role`, `createdAt` and no token.
- [ ] Add `POST /api/v1/auth/login` returning `200` with `accessToken`, `tokenType`, `expiresIn=3600`.
- [ ] Mount the auth router in `main.py`.
- [ ] Add API tests with dependency overrides for: successful registration shape, duplicate 409, role/extra field 422 (no account created), login 200 shape, invalid credentials 401 with identical message for unknown email and wrong password, and no sensitive data in responses.
- [ ] Verify no token is returned from registration.

**Done when:** `pytest tests/auth/unit/api/test_auth_api.py -q -k "register or login"` passes.

## T24 — Implement profile and logout endpoints with API tests

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-05, FR-06
- **Files to create/modify:** `services/auth/app/entrypoints/api/v1/routes/auth_router.py`, `tests/auth/unit/api/test_auth_api.py`
- **Depends on:** T11, T21, T23

- [ ] Add `GET /api/v1/auth/me` protected by any valid Bearer token returning `id`, `email`, `role`, `createdAt`.
- [ ] Add `POST /api/v1/auth/logout` protected by any valid Bearer token returning `204`.
- [ ] Ensure `/me` and `/logout` return 401 for missing/invalid/expired tokens.
- [ ] Add API tests: profile shape without password fields, 401 cases, logout 204 with valid token, 401 without valid token, and token still valid for a following `/me` request after logout.

**Done when:** `pytest tests/auth/unit/api/test_auth_api.py -q -k "profile or logout or me"` passes.

## T25 — Implement admin user endpoints with API tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-04, FR-07
- **Files to create/modify:** `services/auth/app/entrypoints/api/v1/routes/user_router.py`, `services/auth/app/main.py`, `tests/auth/unit/api/test_user_admin_api.py`
- **Depends on:** T11, T12, T21, T22

- [ ] Add `GET /api/v1/auth/users` protected by admin role returning the full summary list ordered by id.
- [ ] Add `PUT /api/v1/auth/users/{user_id}/role` protected by admin role with `AssignRoleInput` body, returning `200` with user summary including idempotent same-role calls.
- [ ] Mount the user router in `main.py`.
- [ ] Add API tests with dependency overrides for 200 list shape/no credentials, 403 for non-admin roles, 401 for missing/invalid tokens, successful role update, idempotent same-role 200, 404 missing target, 409 self-change, 409 last admin, and 422 invalid role/extra fields.

**Done when:** `pytest tests/auth/unit/api/test_user_admin_api.py -q` passes.

## T26 — Implement bootstrap admin CLI and unit tests

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-08
- **Files to create/modify:** `services/auth/app/entrypoints/cli/__init__.py`, `services/auth/app/entrypoints/cli/bootstrap_admin.py`, `tests/auth/unit/entrypoints/__init__.py`, `tests/auth/unit/entrypoints/test_bootstrap_admin_cli.py`
- **Depends on:** T06, T13, T15, T19

- [ ] Build settings and validate `AUTH_BOOTSTRAP_ADMIN_EMAIL`/`AUTH_BOOTSTRAP_ADMIN_PASSWORD` using the shared registration validation rules before opening a DB session.
- [ ] Run `BootstrapAdminUseCase` and exit `0` on creation or existing-admin no-op.
- [ ] Map validation/config errors to exit `2`; non-admin email conflict to exit `3`; unexpected/DB errors to exit `1`.
- [ ] Never print or include passwords, hashes, or secrets in output/errors.
- [ ] Add unit tests for each exit code, idempotent existing admin, and no secret leakage.
- [ ] Document the invocation `python -m app.entrypoints.cli.bootstrap_admin` from `services/auth`.

**Done when:** `pytest tests/auth/unit/entrypoints/test_bootstrap_admin_cli.py -q` passes.

## T27 — Add integration test for the complete auth API flow

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-07
- **Files to create/modify:** `tests/auth/integration/test_auth_flow_api.py`
- **Depends on:** T07, T08, T17, T18, T19, T20, T23, T24, T25

- [ ] Wire the real app to the test PostgreSQL database (real repository/session, real Argon2 and JWT services).
- [ ] Cover register → login → profile → admin list → assign role → re-login gets new role while pre-change token still reports old role.
- [ ] Cover logout 204 and token still usable afterward.
- [ ] Cover admin self-role rejection, last-admin rejection, same-role idempotency, and response bodies with no credential fields.
- [ ] Do not reuse the bootstrap seed in ways that bypass assertions.

**Done when:** `pytest -m integration tests/auth/integration/test_auth_flow_api.py -q` passes when Docker is available.

## T28 — Add last-admin concurrency integration test

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-07
- **Files to create/modify:** `tests/auth/integration/test_role_change_concurrency.py`
- **Depends on:** T20, T25, T17

- [ ] Seed two admin accounts.
- [ ] Start two concurrent role-change requests/transactions where each admin attempts to demote the other.
- [ ] Assert that at most one succeeds, the other receives `LAST_ADMIN_PROTECTED`, and at least one admin remains in the database.
- [ ] Ensure the test cleans up transactions/sessions and is deterministic (no unbounded sleeps).

**Done when:** `pytest -m integration tests/auth/integration/test_role_change_concurrency.py -q` passes when Docker is available.

## T29 — Add bootstrap admin CLI integration test

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-08
- **Files to create/modify:** `tests/auth/integration/test_bootstrap_admin_cli.py`
- **Depends on:** T17, T19, T26

- [ ] Run the bootstrap CLI against the isolated test database and verify an admin account is created with a valid Argon2id hash.
- [ ] Re-run the CLI with the same admin email and verify exit `0` with no duplicate account.
- [ ] Attempt bootstrap with an email belonging to a non-admin account and verify exit `3` and unchanged role.
- [ ] Assert no password or hash appears in captured output.

**Done when:** `pytest -m integration tests/auth/integration/test_bootstrap_admin_cli.py -q` passes when Docker is available.

## T30 — Document auth environment configuration and update documentation contracts

- **Estimate:** 25 minutes
- **Functional requirements covered:** Support for FR-01 to FR-08, FR-08
- **Files to create/modify:** `docs/configuracion.md`, `tests/infrastructure/test_documentation_contract.py`
- **Depends on:** T02, T06

- [ ] Document `AUTH_JWT_SECRET` (required, secret, at least 32 characters, no `change_me` placeholder), its purpose, and that token TTL/algorithms/database name are fixed.
- [ ] Document `AUTH_BOOTSTRAP_ADMIN_EMAIL` and `AUTH_BOOTSTRAP_ADMIN_PASSWORD` as bootstrap-only variables, their validation, and the CLI procedure.
- [ ] Document the auth service database variables reuse (`AUTH_DB_USER`, `AUTH_DB_PASSWORD`) and optional `AUTH_DB_HOST`/`AUTH_DB_PORT` defaults.
- [ ] Write the documentation in Spanish and preserve existing phase-000 statements/contracts that remain valid.
- [ ] Extend documentation contract tests for the new auth variables if needed.

**Done when:** `pytest tests/infrastructure/test_documentation_contract.py tests/infrastructure/test_environment_contract.py -q` passes.

## T31 — Run final quality gates and scope audit

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-08
- **Files to inspect:** `services/auth/`, `tests/auth/`, `.env.example`, `docs/configuracion.md`, `pyproject.toml`, `tests/infrastructure/`
- **Depends on:** T27, T28, T29, T30

- [ ] Run all non-integration tests.
- [ ] Run all integration tests with Docker available.
- [ ] Run Ruff check and format verification on auth service and tests.
- [ ] Confirm `services/auth/app/domain/` imports no FastAPI, Pydantic, SQLAlchemy, PyJWT, Argon2, or database driver.
- [ ] Confirm no `.env`, real secret, cache, or runtime data file is pending in Git.
- [ ] Confirm `docker-compose.yml` was not changed and still defines only `postgres`.
- [ ] Confirm all spec scenarios (W-01..W-13, B-01..B-17) are covered by automated tests.

**Done when:** `pytest -m "not integration" -q`, `pytest -m integration -q` (with Docker), `ruff check services/auth tests/auth tests/infrastructure`, and `ruff format --check services/auth tests/auth tests/infrastructure` all exit with code `0`, and `git status --short` shows no secret or runtime-data files.
