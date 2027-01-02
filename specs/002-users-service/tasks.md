# Tasks: API Users - Patient Management

## Execution rules

- Implement tasks in numbered order; a task must not start until every listed dependency is complete.
- Each task is sized for approximately 20-30 minutes.
- Functional requirement identifiers (`FR-*`) refer to the mapping in `specs/002-users-service/plan.md`.
- Follow `AGENT.md`: identifiers in English, comments/docstrings in Spanish, no framework imports in the domain layer, no primitive format validation in use cases.
- Run commands from the repository root unless a command explicitly says otherwise.
- Import the users service as `services.users.app`; do not add `services/users` to pytest `pythonpath` (that would collide with auth's top-level `app` package).
- Integration tests (`-m integration`) require Docker and a disposable PostgreSQL instance; never touch the normal `medical-center` Compose project or its `postgres_data` volume.
- Never log, return, or hardcode secrets, tokens, credentials, password hashes, or personal field values in errors/logs.
- All test checkbox commands must pass before a task is considered complete.

## T01 — Declare users-service dependencies and package roots

- **Estimate:** 20 minutes
- **Functional requirements covered:** Support for FR-01 to FR-12
- **Files to create/modify:** `pyproject.toml`, `services/__init__.py`, `services/users/__init__.py`, `services/users/app/__init__.py`
- **Depends on:** None

- [x] Move `httpx` from `[project.optional-dependencies].dev` to runtime `[project].dependencies` because production adapters use it.
- [x] Keep existing runtime dependencies and the existing `tests/infrastructure`/`tests/auth` test paths and `services/auth` pythonpath entry.
- [x] Do not add `services/users` to `pythonpath`.
- [x] Create package markers `services/__init__.py`, `services/users/__init__.py`, and `services/users/app/__init__.py`.
- [x] Keep the Ruff configuration and the existing `integration` marker.
- [x] Sync the active environment if dependency metadata changed.

**Done when:** `python -c "import tomllib; tomllib.load(open('pyproject.toml', 'rb'))"`, `python -c "import services.users.app, httpx"`, and `pytest --markers` all exit with code `0`, and the latter lists `integration`.

## T02 — Add the shared internal service token to the environment contract

- **Estimate:** 20 minutes
- **Functional requirements covered:** Configuration for FR-12 (internal auth and appointments contracts)
- **Files to create/modify:** `.env.example`, `tests/infrastructure/test_environment_contract.py`
- **Depends on:** None

- [x] Add `INTERNAL_SERVICE_TOKEN=change_me_internal_service_token_minimum_32_characters` to `.env.example`.
- [x] Add `INTERNAL_SERVICE_TOKEN` to the required and secret variable sets in the environment contract test.
- [x] Keep every existing variable and placeholder unchanged, including `USERS_DB_*` and `AUTH_JWT_SECRET`.
- [x] Add a contract assertion that the placeholder is at least 32 characters, matching the shared-token validation rule.
- [x] Do not add real secrets or optional variables with defaults to `.env.example`.

**Done when:** `pytest tests/infrastructure/test_environment_contract.py -q` passes.

## T03 — Implement users settings and enable users test discovery

- **Estimate:** 30 minutes
- **Functional requirements covered:** Configuration for FR-01 to FR-12; settings for FR-09 and FR-12
- **Files to create/modify:** `pyproject.toml`, `services/users/app/config.py`, `tests/users/unit/infrastructure/test_settings.py`
- **Depends on:** T01, T02

- [x] Implement `Settings` with `USERS_DB_USER`, `USERS_DB_PASSWORD` (`SecretStr`), `USERS_DB_HOST="postgres"` (`5432`), and derived `database_url` targeting fixed `users_db`.
- [x] Add explicit alias fields for shared `AUTH_JWT_SECRET` and `INTERNAL_SERVICE_TOKEN`, both required `SecretStr` with no `change_me` placeholder, JWT min 32 chars, and no secret in `repr`.
- [x] Add optional `USERS_AUTH_BASE_URL="http://auth:8001"`, optional `USERS_APPOINTMENTS_BASE_URL=None`, auth/appointments timeout defaults/floats, reconciliation enabled/interval/batch settings with plan ranges.
- [x] Validate non-empty DB user/host, ports 1-65535, HTTP(S) URLs, timeouts `>0` and `<=30`, interval 5-3600, batch 1-500; strip/normalize trailing URL slash as planned.
- [x] Add `tests/users` to pytest `testpaths` now that the first users test exists, while retaining existing test paths.
- [x] Add tests for valid load, every validation failure, defaults, derived URL without logging credentials, and redacted `repr`.

**Done when:** `pytest tests/users/unit/infrastructure/test_settings.py -q` passes and `pytest --collect-only -q` includes existing auth/infrastructure tests without import errors.

## T04 — Define users domain exceptions

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-11; supports FR-01 to FR-10 error handling
- **Files to create/modify:** `services/users/app/domain/__init__.py`, `services/users/app/domain/exceptions/__init__.py`, `services/users/app/domain/exceptions/patient_exceptions.py`, `services/users/app/domain/exceptions/access_exceptions.py`, `services/users/app/domain/exceptions/integration_exceptions.py`, `tests/users/unit/domain/test_domain_contracts.py`
- **Depends on:** T01

- [x] Define patient exceptions: `InvalidPatientDataException`, `PatientAlreadyInactiveException`, `PatientAlreadyActiveException`, `PatientInactiveException`, `DuplicateDniException`, `PatientNotFoundException`, `AccountAlreadyLinkedException`, `LinkedAccountConflictException`, `AccountNotEligibleException`, `PatientNotLinkedException`, `PatientAccessRevokedException`.
- [x] Define access exceptions: `InvalidTokenException`, `TokenExpiredException`, `ForbiddenException`, `InvalidInternalServiceTokenException`.
- [x] Define integration exceptions: `AccountDirectoryUnavailableException`, `AppointmentsDirectoryUnavailableException`.
- [x] Keep exceptions as pure domain types with no FastAPI/SQLAlchemy/Pydantic imports.
- [x] Add tests asserting distinct exception types/subclasses and that domain exception modules import only the standard library.

**Done when:** `pytest tests/users/unit/domain/test_domain_contracts.py -q` passes.

## T05 — Implement patient enums, entity invariants, and `create_new`

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-10 (domain data); FR-01, FR-05, FR-06, FR-09 validation
- **Files to create/modify:** `services/users/app/domain/entities/__init__.py`, `services/users/app/domain/entities/patient.py`, `tests/users/unit/domain/test_patient_entity.py`
- **Depends on:** T04

- [x] Define `Role(StrEnum)` with `admin`, `receptionist`, `patient`, `doctor` and `PatientStatus(StrEnum)` with `active`, `inactive`.
- [x] Define the `@dataclass Patient` with all table fields plus optional identity/timestamps.
- [x] Enforce normalization and invariants in `__post_init__`: trimmed names/DNI/phone/address, lower-case trimmed email, non-empty/max-255 texts, 7-digit DNI, 10-digit phone, valid non-future UTC date, valid basic email, valid status, positive/consistent link id + ref, timestamp and deactivation consistency, and saved/unsaved state consistency.
- [x] Implement `create_new(...)` producing an unsaved active patient with optional link data and no timestamps.
- [x] Use only standard-library validation; no Pydantic/email-validator/FastAPI/SQLAlchemy imports.
- [x] Add tests for valid saved/unsaved active/inactive/linked/unlinked entities and every invariant violation, including 255 accepted and 256 rejected.

**Done when:** `pytest tests/users/unit/domain/test_patient_entity.py -q` passes and `rg -n "fastapi|pydantic|sqlalchemy|httpx|jwt" services/users/app/domain` returns no matches.

## T06 — Implement patient entity mutation and lifecycle methods

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-05, FR-06, FR-07, FR-08, FR-09; BR-16, BR-20..BR-23, BR-50..BR-54
- **Files to create/modify:** `services/users/app/domain/entities/patient.py`, `tests/users/unit/domain/test_patient_entity.py`
- **Depends on:** T05

- [x] Implement `update_personal_info(...)`: reject inactive patients, revalidate all resulting values, change only supplied personal fields from the use case, and refresh `updated_at`.
- [x] Implement `change_dni(new_dni, now)`: validate 7 digits, allow active or inactive, change only DNI and `updated_at`.
- [x] Implement `deactivate(now)` and `reactivate(now)` with invalid-state exceptions, `deactivated_at` set/cleared, `updated_at` refreshed, and all other fields preserved.
- [x] Implement `link_account(account_id, reference, now)` replacing link fields and refreshing `updated_at`; implement `unlink_account(now)` clearing both fields only when linked.
- [x] Do not add account-role checks, uniqueness queries, or conditional revocation logic to the entity.
- [x] Add tests for each success and invalid-state path, exact timestamp changes, no-op unlink behavior, and preservation of personal data/link data across lifecycle transitions.

**Done when:** `pytest tests/users/unit/domain/test_patient_entity.py -q` passes.

## T07 — Define repository and service ports

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-12 (contracts); FR-09 reconciliation, FR-12 integrations
- **Files to create/modify:** `services/users/app/domain/repositories/__init__.py`, `services/users/app/domain/repositories/patient_repository.py`, `services/users/app/domain/services/__init__.py`, `services/users/app/domain/services/account_directory.py`, `services/users/app/domain/services/appointments_directory.py`, `services/users/app/domain/services/clock.py`, `services/users/app/domain/services/reference_generator.py`, `services/users/app/domain/services/token_verifier.py`, `tests/users/unit/domain/test_domain_contracts.py`
- **Depends on:** T04, T05

- [x] Define `AccountLinkBinding` and `PatientRepository` ABC with all plan methods: reads, locked read, search/list, linked-account listing, add/save, conditional link revocation.
- [x] Define `AccountDescriptor` and `AccountDirectory.lookup(account_ids)` ABC; missing accounts are omitted by contract, failures raise `AccountDirectoryUnavailableException`.
- [x] Define `AppointmentOrder(StrEnum)` (`asc`/`desc`) in the domain appointments module, `AppointmentSummary` frozen dataclass, and `AppointmentsDirectory.list_for_patient(patient_id, order)` ABC.
- [x] Define `TokenPayload` frozen dataclass (`account_id`, local `Role`, `expires_at`) and `TokenVerifier.verify` ABC.
- [x] Define `OpaqueReferenceGenerator.generate` and `Clock.now` ABCs.
- [x] Add tests proving abstractions cannot be instantiated, DTO/port dataclasses have expected fields, `AppointmentOrder` values are exact, and no domain service imports external frameworks.

**Done when:** `pytest tests/users/unit/domain/test_domain_contracts.py -q` passes.

## T08 — Implement patient Pydantic DTOs

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-09
- **Files to create/modify:** `services/users/app/application/__init__.py`, `services/users/app/application/dtos/__init__.py`, `services/users/app/application/dtos/patient_dtos.py`, `tests/users/unit/application/test_patient_dtos.py`
- **Depends on:** T05

- [x] Create `RegisterPatientInput` with required fields, optional positive `linkedAccountId`, camelCase aliases, `extra="forbid"`, trim/lower normalization, max 255, DNI/phone/email/date validation, and non-future UTC DOB.
- [x] Create `UpdatePatientInput` with optional personal fields only, supplied null/empty rejection, `model_fields_set` non-empty requirement, and DNI/unknown fields rejected by `extra="forbid"`.
- [x] Create `ChangePatientDniInput`, `LinkAccountInput`, `SearchPatientsQuery`, `ListPatientsQuery`, and `PatientOutput` per the plan.
- [x] Ensure output exposes `linkedAccountRef` but never internal `linkedAccountId`, and uses camelCase aliases plus UTC/ISO serialization.
- [x] Add tests for all valid boundaries, normalization, missing/null/empty cases, DNI-in-PATCH rejection, extra fields, wildcard-safe criteria, output aliases, and absence of internal fields.

**Done when:** `pytest tests/users/unit/application/test_patient_dtos.py -q` passes.

## T09 — Implement appointment and eligibility DTOs

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-10
- **Files to create/modify:** `services/users/app/application/dtos/appointment_dtos.py`, `tests/users/unit/application/test_patient_dtos.py`
- **Depends on:** T07, T08

- [x] Add `AppointmentSummaryOutput` with all required camelCase summary fields and aware timestamp validation/UTC serialization.
- [x] Reuse the domain `AppointmentOrder` for order-query validation; do not define a duplicate enum.
- [x] Add `PatientEligibilityOutput` with `patientId` and `isActive`.
- [x] Reject non-empty/required violations and naive appointment timestamps; accept all arbitrary non-empty status texts.
- [x] Add tests for valid serialization, order values, naive/empty-field rejection, and extra-field behavior.

**Done when:** `pytest tests/users/unit/application/test_patient_dtos.py -q` passes.

## T10 — Implement local JWT verification

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-11; supports authorization on FR-02 to FR-10
- **Files to create/modify:** `services/users/app/infrastructure/__init__.py`, `services/users/app/infrastructure/services/__init__.py`, `services/users/app/infrastructure/services/jwt_token_service.py`, `tests/users/unit/infrastructure/test_jwt_token_service.py`
- **Depends on:** T07

- [x] Implement `JwtTokenService(TokenVerifier)` using PyJWT HS256 only and the shared secret constructor argument.
- [x] Require `sub`, `role`, `iat`, `exp`, parse positive integer `sub`, map role strings to local `Role`, and return `TokenPayload` with UTC expiry.
- [x] Map expired signatures to `TokenExpiredException`; map malformed, tampered, wrong-secret, missing-claim, invalid-sub, or invalid-role tokens to `InvalidTokenException`.
- [x] Never issue tokens, accept other algorithms, log tokens, or include the secret in errors.
- [x] Add tests using tokens produced with PyJWT for valid claims, expiry, tampering, wrong secret, missing claims, invalid sub/role, and algorithm restriction.

**Done when:** `pytest tests/users/unit/infrastructure/test_jwt_token_service.py -q` passes.

## T11 — Implement opaque reference generator and system clock

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-01, FR-09, FR-07, FR-08, FR-05, FR-06
- **Files to create/modify:** `services/users/app/infrastructure/services/secrets_reference_generator.py`, `services/users/app/infrastructure/services/system_clock.py`, `tests/users/unit/infrastructure/test_secrets_reference_generator.py`, `tests/users/unit/infrastructure/test_system_clock.py`
- **Depends on:** T07

- [x] Implement `SecretsReferenceGenerator` using `secrets.token_urlsafe(24)`, returning URL-safe non-empty refs up to 64 chars and never deriving from personal data.
- [x] Implement `SystemClock.now()` returning timezone-aware UTC datetime.
- [x] Add tests for reference length/alphabet/uniqueness over many calls, no dependency on DNI/account inputs, and UTC-aware clock output.

**Done when:** `pytest tests/users/unit/infrastructure/test_secrets_reference_generator.py tests/users/unit/infrastructure/test_system_clock.py -q` passes.

## T12 — Implement SQLAlchemy `PatientModel` and base

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-09 persistence
- **Files to create/modify:** `services/users/app/infrastructure/db/__init__.py`, `services/users/app/infrastructure/db/base.py`, `services/users/app/infrastructure/db/models/__init__.py`, `services/users/app/infrastructure/db/models/patient_model.py`, `tests/users/unit/infrastructure/test_patient_model.py`
- **Depends on:** T01, T05

- [x] Create synchronous SQLAlchemy 2.0 `Base` and `PatientModel` mapping table `patients` with all columns/types/defaults from plan section 3.1.
- [x] Add constraints/indexes named exactly: unique DNI/account-id/account-ref, DNI/phone/email/non-empty/link-pair/link-positive/status-deactivation/timestamp-order checks, and lower-name ordering index.
- [x] Keep `linked_account_id`, `linked_account_ref`, and `deactivated_at` nullable; timestamps timezone-aware with server defaults for create/update.
- [x] Do not add a soft-delete flag separate from status, auditing table, appointment fields, or cross-database FK.
- [x] Add unit metadata tests for table/columns/nullability/types/defaults, constraint names and expressions, index existence, and absence of forbidden tables/columns.

**Done when:** `pytest tests/users/unit/infrastructure/test_patient_model.py -q` passes.

## T13 — Implement settings-driven engine and session factory

- **Estimate:** 20 minutes
- **Functional requirements covered:** Persistence for FR-01 to FR-09
- **Files to create/modify:** `services/users/app/infrastructure/db/session.py`, `tests/users/unit/infrastructure/test_session.py`
- **Depends on:** T03, T12

- [x] Implement `create_engine_and_session_factory(settings)` with synchronous SQLAlchemy/psycopg, `pool_pre_ping=True`, and `Session` factory.
- [x] Build URLs from settings for fixed `users_db`, URL-encoding credentials, and never logging the password or URL.
- [x] Add tests constructing engine without connecting, verifying dialect/database name/session factory behavior and no credential leakage in `repr`/errors.

**Done when:** `pytest tests/users/unit/infrastructure/test_session.py -q` passes.

## T14 — Configure Alembic and create the initial patients migration

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-09 schema
- **Files to create/modify:** `services/users/alembic.ini`, `services/users/migrations/env.py`, `services/users/migrations/script.py.mako`, `services/users/migrations/versions/0001_create_patients_table.py`
- **Depends on:** T12, T13

- [x] Configure Alembic script location, repository-root sys.path insertion, `Settings` URL resolution for `users_db`, and `Base.metadata` target.
- [x] Support online and offline migration modes and never print credentials.
- [x] Create revision `0001_create_patients_table` with identity PK, all columns, named checks, named unique constraints, and ordering index; implement downgrade by dropping them.
- [x] Do not seed data, create auth/account tables, add appointment columns, or touch `auth_db`.
- [x] Confirm no auth migration is added by this feature.

**Done when:** with required users/auth/shared environment values loaded, `alembic -c services/users/alembic.ini heads` reports a single `0001` head and `alembic -c services/users/alembic.ini upgrade head --sql` exits `0` and emits `CREATE TABLE patients` with the expected constraints.

## T15 — Build isolated users integration harness and migration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** Support for persistence verification for FR-01 to FR-09
- **Files to create/modify:** `tests/users/integration/conftest.py`, `tests/users/integration/test_migrations.py`
- **Depends on:** T13, T14

- [x] Start a disposable PostgreSQL container/project reachable on loopback-only ephemeral port with dedicated name and generated test credentials; never use normal `medical-center` project or `postgres_data`.
- [x] Provide session-scoped fixtures for test DB URL, engine/session factory, migration execution, and cleanup; skip cleanly only when Docker is unavailable.
- [x] Create test database/schema owned by test user as needed; do not modify repository `.env` or tracked files.
- [x] Assert upgrade creates all columns, identity, checks, unique constraints, nullable link fields, and index; assert downgrade removes the table cleanly.
- [x] Never output credentials in fixture logs or assertion messages.

**Done when:** `pytest -m integration tests/users/integration/test_migrations.py -q` passes when Docker is available and does not affect the normal Compose project.

## T16 — Implement repository reads, search, and list with integration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-02, FR-03, FR-04, FR-09 (lookup); FR-01..FR-08 mapping support
- **Files to create/modify:** `services/users/app/infrastructure/repositories/__init__.py`, `services/users/app/infrastructure/repositories/postgres_patient_repository.py`, `tests/users/integration/test_postgres_patient_repository.py`
- **Depends on:** T07, T12, T15

- [x] Implement `get_by_id`, `get_by_dni`, `get_by_linked_account_id`, `list_all`, and `search` mapping ORM rows to `Patient` entities (including inactive rows where required).
- [x] Implement active-only search with exact DNI, lower-case literal partial first/last name using escaped `LIKE`, AND criteria, empty criteria active-all behavior, and lower-name/id ordering.
- [x] Implement list all with active-only default, `include_inactive` option, same ordering, and no pagination.
- [x] Add integration tests for ID/DNI/linked lookup, missing returns `None`, leading-zero DNI, duplicates allowed phone/email, search criteria/AND/wildcard literals, inactive exclusion/default list inclusion, ordering/tiebreak, and complete no-limit result sets.

**Done when:** `pytest -m integration tests/users/integration/test_postgres_patient_repository.py -q -k "read or lookup or search or list"` passes when Docker is available.

## T17 — Implement repository add/save and constraint translation

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-05, FR-06, FR-09, FR-11 (atomicity)
- **Files to create/modify:** `services/users/app/infrastructure/repositories/postgres_patient_repository.py`, `tests/users/integration/test_postgres_patient_repository.py`
- **Depends on:** T16

- [x] Implement `add`: persist unsaved entity, flush/refresh generated identity/timestamps, return persisted entity, never commit.
- [x] Implement `save`: persist mutable entity changes, return refreshed entity, map missing target to `PatientNotFoundException`, never commit.
- [x] Map named unique constraint violations to `DuplicateDniException` or `AccountAlreadyLinkedException`; let unknown integrity errors surface for transaction rollback.
- [x] Add integration tests for ID/timestamp population, active/inactive and linked persistence, duplicate DNI across statuses, duplicate linked account, missing-target save, and unchanged rows after failed transactions.

**Done when:** `pytest -m integration tests/users/integration/test_postgres_patient_repository.py -q -k "add or save or constraint or duplicate"` passes when Docker is available.

## T18 — Implement repository locking, linked-account listing, and conditional revocation

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-05..FR-09, FR-11, FR-09 reconciliation
- **Files to create/modify:** `services/users/app/infrastructure/repositories/postgres_patient_repository.py`, `tests/users/integration/test_postgres_patient_repository.py`
- **Depends on:** T17

- [x] Implement `get_by_id_for_update` with `SELECT ... FOR UPDATE` inside current transaction and return `None` when missing.
- [x] Implement `list_linked_accounts` returning ordered `AccountLinkBinding` pairs for all non-null internal account IDs.
- [x] Implement `revoke_link_if_matches(patient_id, account_id, now)` as a single conditional update clearing both link columns and refreshing `updated_at` only when id and account id match; return rowcount bool.
- [x] Ensure no method commits and no physical delete method exists.
- [x] Add integration tests for lock acquisition/visibility in a second transaction, empty/ordered linked bindings, successful conditional clear, mismatched account no-op, timestamp update, and stale snapshot not clearing a replacement link.

**Done when:** `pytest -m integration tests/users/integration/test_postgres_patient_repository.py -q -k "lock or linked or revoke"` passes when Docker is available.

## T19 — Implement auth account directory HTTP adapter

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-09, FR-12
- **Files to create/modify:** `services/users/app/infrastructure/services/httpx_account_directory.py`, `tests/users/unit/infrastructure/test_httpx_account_directory.py`
- **Depends on:** T07, T03

- [x] Implement `HttpxAccountDirectory.lookup` calling `POST {baseUrl}/api/v1/auth/internal/accounts/lookup` with JSON `accountIds`, `X-Internal-Service-Token`, and configured timeout.
- [x] Validate complete response shape; map found ids to `AccountDescriptor(has_patient_role=role=="patient")`; omitted ids remain absent.
- [x] Map timeouts, transport failures, non-2xx (including auth 401), invalid JSON, and malformed/incomplete payloads to `AccountDirectoryUnavailableException`.
- [x] Never log tokens/response bodies or expose credentials; support injected `httpx.Client` and close owned clients.
- [x] Add MockTransport tests for method/path/header/body, found/missing/empty cases, every error mode, and no partial result on invalid payload.

**Done when:** `pytest tests/users/unit/infrastructure/test_httpx_account_directory.py -q` passes.

## T20 — Implement appointments directory HTTP adapter

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-02, FR-09, FR-10, FR-12
- **Files to create/modify:** `services/users/app/infrastructure/services/httpx_appointments_directory.py`, `tests/users/unit/infrastructure/test_httpx_appointments_directory.py`
- **Depends on:** T07, T03

- [x] Implement `HttpxAppointmentsDirectory.list_for_patient` calling the planned internal appointments URL with `order`, service token, and configured timeout; raise dependency exception without network when base URL is unset.
- [x] Validate every appointment item's required fields, types, aware timestamp, non-empty identifiers/texts, and `patientId` equality before returning any item.
- [x] Return `[]` only for a valid successful empty `appointments` payload; map timeouts/transport/non-2xx/invalid JSON/malformed/partial/mismatched items to `AppointmentsDirectoryUnavailableException`.
- [x] Support injected `httpx.Client`, close owned clients, no retries, no logging of tokens/PII.
- [x] Add MockTransport tests for unset URL, request contract, valid empty/list, every malformed field, wrong patient id, non-2xx, timeout, transport error, and no partial response.

**Done when:** `pytest tests/users/unit/infrastructure/test_httpx_appointments_directory.py -q` passes.

## T21 — Build shared unit-test fakes

- **Estimate:** 30 minutes
- **Functional requirements covered:** Support for testing FR-01 to FR-10
- **Files to create/modify:** `tests/users/conftest.py`, `tests/users/unit/application/test_fakes.py`
- **Depends on:** T05, T06, T07

- [x] Implement in-memory fake `PatientRepository` with unique-constraint simulation, call recording, row-lock semantics, configurable not-found/duplicates, linked binding listing, conditional revocation.
- [x] Implement fake `AccountDirectory`, `AppointmentsDirectory`, `OpaqueReferenceGenerator`, `Clock`, and `TokenVerifier` with deterministic outputs and configurable outages/malformed responses.
- [x] Expose reusable pytest fixtures for fake repository, directory descriptors, appointment lists, generator sequence, frozen clock, and token payloads.
- [x] Add a test module verifying fakes satisfy abstract interfaces and record expected interactions/errors.

**Done when:** `pytest tests/users/unit/application/test_fakes.py -q` passes.

## T22 — Implement `RegisterPatientUseCase`

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01
- **Files to create/modify:** `services/users/app/application/use_cases/__init__.py`, `services/users/app/application/use_cases/patient/__init__.py`, `services/users/app/application/use_cases/patient/register_patient_use_case.py`, `tests/users/unit/application/test_register_patient_use_case.py`
- **Depends on:** T06, T07, T08, T21

- [x] Pre-check duplicate DNI and existing linked account without writes; with a link verify target through one account-directory lookup before creating.
- [x] Translate missing/non-patient target to `AccountNotEligibleException`, outage to `AccountDirectoryUnavailableException`, and preserve local duplicate errors.
- [x] Construct `Patient.create_new` with optional link fields and fresh reference, persist via repository, return `PatientOutput`.
- [x] Ensure no account creation/modification, no external call when unlinked, and no save on any rejection.
- [x] Add tests for W-01..W-05 style success, W-02/W-03 linked/unlinked, W-27 boundary, B-21..B-24, duplicate pre-check and race, invalid entity propagation, response no internal account id.

**Done when:** `pytest tests/users/unit/application/test_register_patient_use_case.py -q` passes.

## T23 — Implement staff and self patient consultation use cases

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-02
- **Files to create/modify:** `services/users/app/application/use_cases/patient/get_patient_use_case.py`, `services/users/app/application/use_cases/patient/get_own_patient_use_case.py`, `tests/users/unit/application/test_consult_and_search_use_cases.py`
- **Depends on:** T08, T21

- [x] Implement `GetPatientUseCase` returning any active/inactive patient by id or raising `PatientNotFoundException`.
- [x] Implement `GetOwnPatientUseCase` resolving by linked account id, denying missing link, then live-verifying current account `has_patient_role` through account directory.
- [x] Map invalid/missing live role to `PatientAccessRevokedException`, outage to dependency exception, and never return patient data on denial or mutate links.
- [x] Add unit tests for staff active/inactive, missing, self linked active/inactive, no link, role lost, directory outage, and absence of link-clearing repository calls.

**Done when:** `pytest tests/users/unit/application/test_consult_and_search_use_cases.py -q` passes.

## T24 — Implement patient search and list use cases

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-03, FR-04
- **Files to create/modify:** `services/users/app/application/use_cases/patient/search_patients_use_case.py`, `services/users/app/application/use_cases/patient/list_patients_use_case.py`, `tests/users/unit/application/test_consult_and_search_use_cases.py`
- **Depends on:** T08, T21, T23

- [x] Implement search passing normalized absent/string criteria to repository and mapping active results to `PatientOutput`; empty result returns `[]`.
- [x] Implement list passing `include_inactive` flag and mapping ordered results.
- [x] Do not sort/loop-filter in the use case; repository owns query semantics/order.
- [x] Add tests for absent criteria, exact/partial criteria handoff, no matches, include-inactive flag forwarded, and complete mapping.

**Done when:** `pytest tests/users/unit/application/test_consult_and_search_use_cases.py -q` passes.

## T25 — Implement `UpdatePatientUseCase`

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-05
- **Files to create/modify:** `services/users/app/application/use_cases/patient/update_patient_use_case.py`, `tests/users/unit/application/test_update_and_dni_use_cases.py`
- **Depends on:** T06, T08, T21

- [x] Load with row lock; missing raises `PatientNotFoundException`; inactive raises `PatientInactiveException` without writes.
- [x] Determine supplied fields from DTO `model_fields_set`, merge with current entity values, call `update_personal_info` with frozen clock, save, return output.
- [x] Never accept/alter DNI/status/link in this flow; no save on invalid/state error; only supplied fields change.
- [x] Add tests for one/multiple fields, omitted retained, timestamp refreshed, missing/inactive rejection, DNI not passed, save call count, and no change on failure.

**Done when:** `pytest tests/users/unit/application/test_update_and_dni_use_cases.py -q -k "update"` passes.

## T26 — Implement `ChangePatientDniUseCase`

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-06
- **Files to create/modify:** `services/users/app/application/use_cases/patient/change_patient_dni_use_case.py`, `tests/users/unit/application/test_update_and_dni_use_cases.py`
- **Depends on:** T06, T21, T25

- [x] Load target with row lock; missing raises not found; same current DNI returns unchanged output/no timestamp/save.
- [x] Pre-check duplicate DNI across all statuses via repository, raising duplicate; entity `change_dni` validates format and updates only DNI/timestamp.
- [x] Persist via save and propagate repository duplicate race; allow active and inactive records.
- [x] Add tests for active/inactive success, same-value no-op, pre-check duplicate, repository race duplicate, missing, invalid format propagation, and preserved fields/status/deactivation.

**Done when:** `pytest tests/users/unit/application/test_update_and_dni_use_cases.py -q -k "dni"` passes.

## T27 — Implement deactivate and reactivate use cases

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-07, FR-08
- **Files to create/modify:** `services/users/app/application/use_cases/patient/deactivate_patient_use_case.py`, `services/users/app/application/use_cases/patient/reactivate_patient_use_case.py`, `tests/users/unit/application/test_lifecycle_use_cases.py`
- **Depends on:** T06, T08, T21

- [x] Deactivation locks row, rejects missing/inactive, calls entity `deactivate(now)`, saves and returns output while preserving personal/link data.
- [x] Reactivation locks row, rejects missing/active, defensively checks link owner and raises `LinkedAccountConflictException` without changes if another record owns same account id, then calls `reactivate(now)` and saves.
- [x] No auth calls or account modifications in either use case.
- [x] Add tests for happy paths/timestamps, missing, already-inactive/active, link preservation, defensive conflict leaving inactive, and save not called on failure.

**Done when:** `pytest tests/users/unit/application/test_lifecycle_use_cases.py -q` passes.

## T28 — Implement link and unlink account use cases

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `services/users/app/application/use_cases/patient/link_account_use_case.py`, `services/users/app/application/use_cases/patient/unlink_account_use_case.py`, `tests/users/unit/application/test_account_link_use_cases.py`
- **Depends on:** T06, T08, T21

- [x] Link flow: verify patient exists before external call, verify account with single lookup, reject missing/non-patient, then lock patient and re-check existence.
- [x] Treat linking same already-eligible account as idempotent no-op without new ref/timestamp/save; reject account owned by another patient; otherwise generate ref, call entity link and save.
- [x] Unlink flow: lock patient, missing not found, if linked clear link/refresh and save; if already unlinked return unchanged without save.
- [x] Ensure no save on auth or validation failure, works active/inactive, and never exposes internal account id in output.
- [x] Add unit tests for success/register-independent link, replace, same idempotency, invalid/missing target, outage, already linked, missing patient order, remove/idempotent remove, preserved personal data, ref regeneration.

**Done when:** `pytest tests/users/unit/application/test_account_link_use_cases.py -q` passes.

## T29 — Implement staff and patient appointment use cases

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-10
- **Files to create/modify:** `services/users/app/application/use_cases/patient/get_patient_appointments_use_case.py`, `services/users/app/application/use_cases/patient/get_own_appointments_use_case.py`, `tests/users/unit/application/test_appointments_use_cases.py`
- **Depends on:** T07, T09, T21

- [x] Staff flow: check local patient exists (active/inactive allowed) before source call; missing raises not found and no source call.
- [x] Patient flow: resolve link + live role verification without mutation before source call; deny no link/revoked role and propagate auth outage.
- [x] Call appointments directory once with requested order; successful empty returns `[]`; propagate dependency error.
- [x] Validate all items already from adapter then stable-sort by `scheduled_at` and `appointment_id` according to `asc`/`desc`, map to output.
- [x] Add tests for active/inactive staff, missing, own active/inactive, no link/role lost, auth outage, empty success, source outage propagation, ordering ascending/descending/tiebreak, all statuses/past/future retained.

**Done when:** `pytest tests/users/unit/application/test_appointments_use_cases.py -q` passes.

## T30 — Implement patient eligibility use case

- **Estimate:** 15 minutes
- **Functional requirements covered:** FR-10 (B-37 support)
- **Files to create/modify:** `services/users/app/application/use_cases/patient/get_patient_eligibility_use_case.py`, `tests/users/unit/application/test_appointments_use_cases.py`
- **Depends on:** T09, T21, T29

- [x] Load patient by id including inactive; missing raises `PatientNotFoundException`.
- [x] Return `PatientEligibilityOutput(patientId, isActive)` from status only.
- [x] Do not call directories, modify records, or expose other personal fields.
- [x] Add tests for active, inactive, and missing patients.

**Done when:** `pytest tests/users/unit/application/test_appointments_use_cases.py -q -k "eligibility"` passes.

## T31 — Implement account-link reconciliation use case

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `services/users/app/application/use_cases/patient/reconcile_account_links_use_case.py`, `tests/users/unit/application/test_reconcile_account_links_use_case.py`
- **Depends on:** T07, T21

- [x] Define `ReconcileResult` with checked/revoked counts and no personal fields.
- [x] Load all linked bindings, chunk account ids by configured batch size, perform all directory lookups before applying any revocations.
- [x] Treat omitted/non-patient descriptors as pending revocations; after all lookups succeed call repository `revoke_link_if_matches(patient_id, account_id, now)` for each and count actual clears.
- [x] If any lookup fails, raise/propagate before any clear so transaction/run makes no changes; successful empty bindings return `(0,0)`.
- [x] Add tests for mixed patient/nonpatient/missing accounts, chunking, outage no clears, duplicate/empty bindings, stale replacement conditional no-op, timestamp clock, and no PII in result.

**Done when:** `pytest tests/users/unit/application/test_reconcile_account_links_use_case.py -q` passes.

## T32 — Add internal service token settings to auth

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-12 (shared internal authentication)
- **Files to create/modify:** `services/auth/app/config.py`, `tests/auth/unit/infrastructure/test_settings.py`, `tests/auth/conftest.py`, `tests/auth/integration/conftest.py`
- **Depends on:** T02

- [x] Add required `internal_service_token: SecretStr` to auth `Settings`, read via explicit alias `INTERNAL_SERVICE_TOKEN`, min 32 chars, reject `change_me`, no repr/log leak.
- [x] Keep existing auth DB/JWT/bootstrap settings and fixed values unchanged.
- [x] Update auth test environment fixtures/settings helpers to provide a valid test internal token without adding it to tracked env files.
- [x] Add tests for missing/short/placeholder token, valid load, and redaction.
- [x] Run existing auth unit tests to ensure no regression.

**Done when:** `pytest tests/auth/unit -q` passes.

## T33 — Add auth account lookup repository, DTO, and use case

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-12; supports FR-01, FR-02, FR-09 verification
- **Files to create/modify:** `services/auth/app/domain/repositories/user_repository.py`, `services/auth/app/infrastructure/repositories/postgres_user_repository.py`, `services/auth/app/application/dtos/internal_account_dtos.py`, `services/auth/app/application/dtos/__init__.py`, `services/auth/app/application/use_cases/user/lookup_accounts_use_case.py`, `services/auth/app/application/use_cases/user/__init__.py`, `tests/auth/conftest.py`, `tests/auth/unit/application/test_lookup_accounts_use_case.py`
- **Depends on:** T32

- [x] Add `get_by_ids(user_ids)` to auth repository ABC and PostgreSQL implementation using one parameterized `IN` query mapping users, returning no extra fields.
- [x] Implement `AccountLookupInput` with 1-500 unique positive IDs, extra forbidden; `AccountLookupItem` (`id`, `role`); `AccountLookupOutput` accounts list.
- [x] Implement `LookupAccountsUseCase` calling repository once, sorting found results by id, omitting missing ids, returning only id/role.
- [x] Update existing auth test fakes to implement `get_by_ids`.
- [x] Add unit tests for valid lookup, missing mixed, all missing empty, batch bounds/uniqueness/unknown fields, output field restriction, and repository call recording.

**Done when:** `pytest tests/auth/unit -q` passes.

## T34 — Implement auth internal lookup endpoint and guards

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-12
- **Files to create/modify:** `services/auth/app/domain/exceptions/internal_exceptions.py`, `services/auth/app/domain/exceptions/__init__.py`, `services/auth/app/entrypoints/api/v1/dependencies.py`, `services/auth/app/entrypoints/api/v1/error_handlers.py`, `services/auth/app/entrypoints/api/v1/routes/internal_router.py`, `services/auth/app/entrypoints/api/v1/routes/__init__.py`, `services/auth/app/main.py`, `tests/auth/unit/api/test_internal_accounts_api.py`
- **Depends on:** T33

- [x] Add `InvalidInternalServiceTokenException` and map it to `401 INVALID_INTERNAL_TOKEN` in the auth error handlers without changing existing mappings.
- [x] Add `require_internal_service_token` dependency reading `X-Internal-Service-Token`, rejecting missing/empty, comparing constant-time with configured secret; no user-JWT fallback.
- [x] Expose `POST /api/v1/auth/internal/accounts/lookup` with DTO/use case returning `{"accounts":[{"id","role"}]}` and mount unit router in `main.py`.
- [x] Add API tests for 200 found/missing/empty, 401 missing/wrong token, 422 invalid fields/batch, user JWT rejected, and no email/hash/credential fields.

**Done when:** `pytest tests/auth/unit/api/test_internal_accounts_api.py -q` and `pytest tests/auth/unit -q` pass.

## T35 — Add auth internal lookup integration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-12
- **Files to create/modify:** `tests/auth/integration/test_internal_account_lookup.py`, `tests/auth/integration/conftest.py` (only if needed for internal token settings)
- **Depends on:** T34

- [x] Use existing disposable auth PostgreSQL harness and migrated auth DB; never touch normal project volume.
- [x] Test `PostgresUserRepository.get_by_ids` against multiple real accounts and absent IDs.
- [x] Test the internal route with app wired to real repository/session for found, mixed, and empty IDs; assert only id/role returned and no sensitive fields.
- [x] Test missing/invalid service token rejected before DB access and no changes occur.
- [x] Keep credentials/token values out of logs and assertion messages.

**Done when:** `pytest -m integration tests/auth/integration/test_internal_account_lookup.py -q` passes when Docker is available.

## T36 — Create users FastAPI app skeleton, health endpoint, and uniform error handlers

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-11; error contract for FR-01 to FR-10
- **Files to create/modify:** `services/users/app/main.py`, `services/users/app/entrypoints/__init__.py`, `services/users/app/entrypoints/api/__init__.py`, `services/users/app/entrypoints/api/v1/__init__.py`, `services/users/app/entrypoints/api/v1/error_handlers.py`, `tests/users/unit/api/test_error_handlers.py`
- **Depends on:** T04, T08

- [x] Create FastAPI app factory in `main.py` and `/health` returning `200 {"status":"ok"}`.
- [x] Implement uniform error envelope matching auth (`error.code/message/details`), sanitized validation details (field/type/message only, never values), and generic 500 without stack traces/secrets.
- [x] Map all section 3.6 domain/integration/access exceptions to exact statuses/codes, including both patient-not-linked exceptions, invalid account link, state conflicts, link conflicts, and 503 dependency codes.
- [x] Add tests for health, every mapping, validation envelope with canary value absent, and unhandled exception generic envelope.

**Done when:** `pytest tests/users/unit/api/test_error_handlers.py -q` passes.

## T37 — Implement core FastAPI dependencies and access guards

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-11, FR-12
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/dependencies.py`, `tests/users/unit/api/test_dependencies.py`
- **Depends on:** T03, T07, T10, T11, T13, T19, T20, T36

- [ ] Implement settings, per-request DB session (begin/yield/commit/rollback/close/dispose on owned engine), repository, token verifier, clock, reference generator, auth/appointments directories.
- [ ] Implement `get_current_token_payload` with HTTPBearer(auto_error=False): missing/non-Bearer/invalid/expired behavior through token verifier.
- [ ] Implement role guards `require_admin`, `require_staff`, `require_mutation_staff`, `require_patient` using local `Role` claim values.
- [ ] Implement `require_internal_service_token` reading the header and constant-time comparing configured token; user JWT cannot satisfy it.
- [ ] Add tests with fakes/overrides for all guards, 401/403 behavior, internal token success/failure, DB session commit/rollback/close, and dependency object types.

**Done when:** `pytest tests/users/unit/api/test_dependencies.py -q` passes.

## T38 — Implement use-case dependency providers

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01 to FR-10 wiring
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/dependencies.py`, `tests/users/unit/api/test_dependencies.py`
- **Depends on:** T22, T23, T24, T25, T26, T27, T28, T29, T30, T31, T37

- [ ] Add provider functions for every patient/appointments/eligibility/reconciliation use case, injecting the abstract dependencies already available.
- [ ] Ensure each provider constructs the correct collaborator set (repository/account directory/appointments directory/reference generator/clock/batch size) without business logic.
- [ ] Add tests overriding core dependencies and asserting each provider returns the concrete use-case type with expected behavior on a minimal call or attribute inspection.
- [ ] Keep route-independent wiring in dependencies so API tests can override any abstraction.

**Done when:** `pytest tests/users/unit/api/test_dependencies.py -q` passes.

## T39 — Implement registration endpoint with API tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/__init__.py`, `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py`, `tests/users/unit/api/test_patient_registration_api.py`
- **Depends on:** T22, T36, T37, T38

- [ ] Create `/api/v1/users/patients` router and `POST ""` protected by mutation staff guard, accepting `RegisterPatientInput` and returning `201 PatientOutput`.
- [ ] Mount router in `main.py`; map domain errors through shared handlers without route-local business logic.
- [ ] Add API tests with dependency overrides for admin/receptionist success, doctor/patient forbidden, unauthenticated invalid token, 409 duplicates, 422 malformed/unknown/extra/DNI/phone/email/DOB/empty-link, invalid account link, auth outage 503, and no persistence on failure.
- [ ] Assert response shape/no internal account id and input values absent from validation error details.

**Done when:** `pytest tests/users/unit/api/test_patient_registration_api.py -q` passes.

## T40 — Implement patient consultation, search, and list endpoints

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-02, FR-03, FR-04
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py` (if route registration needs update), `tests/users/unit/api/test_patient_consult_search_list_api.py`
- **Depends on:** T23, T24, T39

- [ ] Add `GET /patients/search` and `GET /patients` with staff guard and query DTOs, returning `200` lists without pagination.
- [ ] Add static routes `GET /patients/me` (patient guard) and `GET /patients/{patient_id}` (staff guard), declared in correct precedence order before any dynamic conflict.
- [ ] Ensure patient cannot use staff/ID routes, inactive patients are returned on direct staff/self lookups, and missing IDs map 404.
- [ ] Add API tests for search/list/consult/self roles, static-vs-dynamic route selection, no-link/role-lost/outage self cases, and response contents.

**Done when:** `pytest tests/users/unit/api/test_patient_consult_search_list_api.py -q` passes.

## T41 — Implement patient modification and administrative DNI endpoints

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-05, FR-06
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py` (if needed), `tests/users/unit/api/test_patient_modification_api.py`
- **Depends on:** T25, T26, T40

- [ ] Add `PATCH /patients/{patient_id}` protected by mutation staff guard with `UpdatePatientInput`, returning updated output.
- [ ] Add `PUT /patients/{patient_id}/dni` protected by admin guard with `ChangePatientDniInput`, returning updated output.
- [ ] Ensure doctors/patients/receptionists are forbidden on admin DNI, doctors/patients forbidden on patch, and DNI field in patch yields 422 even for admins.
- [ ] Add API tests for 200 active/inactive DNI, partial update, empty/null/DNI-in-patch 422, inactive 409, missing 404, duplicate DNI 409, and no calls/writes on errors.

**Done when:** `pytest tests/users/unit/api/test_patient_modification_api.py -q` passes.

## T42 — Implement deactivation and reactivation endpoints

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-07, FR-08
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py` (if needed), `tests/users/unit/api/test_patient_lifecycle_api.py`
- **Depends on:** T27, T41

- [ ] Add `POST /patients/{patient_id}/deactivate` protected by mutation staff.
- [ ] Add `POST /patients/{patient_id}/reactivate` protected by admin only.
- [ ] Map repeated invalid lifecycle states and reactivation link conflict to 409; missing to 404; wrong roles to 403; invalid tokens to 401.
- [ ] Add API tests for success roles/status/timestamps, all forbidden-role combinations, repeated state errors, missing, conflict, and unchanged output on errors.

**Done when:** `pytest tests/users/unit/api/test_patient_lifecycle_api.py -q` passes.

## T43 — Implement account link and unlink endpoints

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py` (if needed), `tests/users/unit/api/test_account_link_api.py`
- **Depends on:** T28, T42

- [ ] Add `PUT /patients/{patient_id}/account-link` protected by mutation staff with `LinkAccountInput`, returning full updated `PatientOutput`.
- [ ] Add `DELETE /patients/{patient_id}/account-link` protected by mutation staff returning full updated `PatientOutput`, idempotent when unlinked.
- [ ] Ensure response exposes only `linkedAccountRef`, never internal account id; map invalid target 422, already linked 409, auth outage 503, missing patient 404, forbidden roles 403.
- [ ] Add API tests for successful link/replace/idempotent same/unlink/idempotent unlink, all errors, preserved personal data, and role restrictions for doctors/patients.

**Done when:** `pytest tests/users/unit/api/test_account_link_api.py -q` passes.

## T44 — Implement staff and patient appointment endpoints

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-10
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/patient_router.py`, `services/users/app/main.py` (if needed), `tests/users/unit/api/test_patient_appointments_api.py`
- **Depends on:** T29, T43

- [ ] Add static `GET /patients/me/appointments` protected by patient guard, declared before dynamic appointment route.
- [ ] Add `GET /patients/{patient_id}/appointments` protected by staff guard.
- [ ] Validate optional `order` query through domain `AppointmentOrder`, default `desc`; invalid returns 422 without calling directory.
- [ ] Add API tests for staff/own access active/inactive, default desc/asc, valid empty 200, source outage 503 (never empty), missing patient 404, auth outage 503, invalid order 422, role restrictions, and static route precedence.

**Done when:** `pytest tests/users/unit/api/test_patient_appointments_api.py -q` passes.

## T45 — Implement internal patient eligibility endpoint

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-10, FR-11, FR-12
- **Files to create/modify:** `services/users/app/entrypoints/api/v1/routes/internal_router.py`, `services/users/app/main.py`, `tests/users/unit/api/test_internal_api.py`
- **Depends on:** T30, T37

- [ ] Create `/api/v1/users/internal` router with `GET /patients/{patient_id}/eligibility` protected only by `require_internal_service_token`.
- [ ] Return `{"patientId", "isActive"}` for active/inactive records; missing returns 404; invalid path returns 422.
- [ ] Ensure user JWT does not satisfy service auth, missing/wrong header returns 401 `INVALID_INTERNAL_TOKEN`, and no personal fields/link data are returned.
- [ ] Mount internal router in `main.py` and add API tests for all success/failure cases.

**Done when:** `pytest tests/users/unit/api/test_internal_api.py -q` passes.

## T46 — Add full API permission matrix and route-precedence tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-11; B-11, B-18, B-25..B-30
- **Files to create/modify:** `tests/users/unit/api/test_permissions_and_errors.py`
- **Depends on:** T39, T40, T41, T42, T43, T44, T45

- [ ] Parameterize every protected patient/route operation across unauthenticated, invalid/expired token, patient, doctor, receptionist, admin identities and assert expected 401/403/2xx before data disclosure.
- [ ] Verify staff doctor list/search/consult/history access, mutation staff restrictions, admin-only DNI/reactivation, patient-only self routes, and no search/list access for patients.
- [ ] Verify static `/search`, `/me`, `/me/appointments` win over dynamic `/{patient_id}` routes for all declared methods.
- [ ] Verify error envelopes for every status/code, validation errors never echo submitted PII, 500 is generic, and internal paths are unreachable with user tokens.
- [ ] Assert no route permits missing auth to alter fake repository state.

**Done when:** `pytest tests/users/unit/api/test_permissions_and_errors.py -q` passes.

## T47 — Implement reconciliation background worker

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09, FR-12
- **Files to create/modify:** `services/users/app/infrastructure/services/link_reconciliation_worker.py`, `tests/users/unit/infrastructure/test_link_reconciliation_worker.py`
- **Depends on:** T03, T11, T13, T16, T19, T31

- [ ] Implement worker with start/stop, cooperative shutdown, and loop that invokes `ReconcileAccountLinksUseCase` with a fresh independent session/transaction per run.
- [ ] Use `asyncio.to_thread` for synchronous DB/HTTP work, wait configured interval between runs, catch/log sanitized failures and continue; no PII/tokens/secrets in logs.
- [ ] Dispose owned engine/resources on stop and support multiple runs/idempotent behavior.
- [ ] Add unit tests with fake use case/session/client/clock for run scheduling, failure retention, sanitized logging, and clean cooperative start/stop without hanging.

**Done when:** `pytest tests/users/unit/infrastructure/test_link_reconciliation_worker.py -q` passes.

## T48 — Implement reconciliation CLI

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `services/users/app/entrypoints/cli/__init__.py`, `services/users/app/entrypoints/cli/reconcile_account_links.py`, `tests/users/unit/entrypoints/__init__.py`, `tests/users/unit/entrypoints/test_reconcile_account_links_cli.py`
- **Depends on:** T11, T13, T16, T17, T18, T19, T31

- [ ] Build settings/session/engine/account directory/clock/repository/use case; validate config before opening DB/network as appropriate.
- [ ] Run reconciliation once and exit `0` on success including zero revocations; invalid config `2`; auth dependency unavailable `3`; unexpected/DB error `1`.
- [ ] Never print tokens, credentials, personal data, or raw responses; print only safe count/status summary.
- [ ] Add unit tests for all exit codes, resource cleanup, and no secret/PII output.

**Done when:** `pytest tests/users/unit/entrypoints/test_reconcile_account_links_cli.py -q` passes.

## T49 — Wire reconciliation worker into FastAPI lifespan

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `services/users/app/main.py`, `tests/users/unit/infrastructure/test_link_reconciliation_worker.py`
- **Depends on:** T47, T48

- [ ] Build lifespan context in `main.py` that starts worker only when `USERS_RECONCILIATION_ENABLED=true` and stops it on shutdown.
- [ ] Use settings-driven engine/session factory/account directory; dispose cleanly; leave `/health` independent of external availability.
- [ ] Add app/lifespan tests with settings override/worker fake for disabled no-start, enabled start, startup/shutdown lifecycle, and router/health availability.
- [ ] Do not make app import instantiate DB connections or start tasks outside lifespan.

**Done when:** `pytest tests/users/unit/infrastructure/test_link_reconciliation_worker.py -q` passes.

## T50 — Add full patient API integration flow test

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-09, FR-10
- **Files to create/modify:** `tests/users/integration/test_patient_flow_api.py`
- **Depends on:** T16, T17, T18, T39, T40, T41, T42, T43, T44, T45

- [ ] Wire real FastAPI app to disposable test PostgreSQL DB, real repository/session/JWT validation, and injected fake auth/appointments directories for deterministic external data.
- [ ] Cover register → search/list → consult → partial update → admin DNI → link/replace/unlink → deactivate → active search/default list exclusion vs direct/self historical access → reactivate → appointments ordering → eligible/ineligible states.
- [ ] Assert timestamps, statuses, link refs, preserved data, role-based responses, and expected errors across the flow.
- [ ] Ensure no worker/network side effects or leaked credentials; use fixture migrations and cleanup.

**Done when:** `pytest -m integration tests/users/integration/test_patient_flow_api.py -q` passes when Docker is available.

## T51 — Add patient concurrency integration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-05, FR-06, FR-09, FR-11
- **Files to create/modify:** `tests/users/integration/test_patient_concurrency.py`
- **Depends on:** T18, T50

- [ ] Test two concurrent registrations with same DNI: exactly one succeeds, other gets duplicate domain/API outcome, one row remains.
- [ ] Test two admin DNI changes claiming same DNI: one succeeds and other conflicts.
- [ ] Test two patients concurrently linking same account: one succeeds and other gets account-already-linked; one-to-one preserved.
- [ ] Test concurrent modify/deactivate/link serialize on row lock and finish in a valid serialized state with no partial fields.
- [ ] Test conditional reconciliation clear racing with link replacement never clears the new account; all sessions/transactions cleaned up deterministically.

**Done when:** `pytest -m integration tests/users/integration/test_patient_concurrency.py -q` passes when Docker is available.

## T52 — Add reconciliation integration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09
- **Files to create/modify:** `tests/users/integration/test_account_link_reconciliation.py`
- **Depends on:** T31, T16, T17, T18, T47, T48

- [ ] Seed real linked/unlinked active/inactive patient rows in disposable DB.
- [ ] With fake/HTTP-stub auth directory returning patient/nonpatient/missing account plus outage, verify successful run clears only ineligible/missing links, preserves personal data/status, updates timestamps, and leaves unlinked rows untouched.
- [ ] Verify outage run raises/reports dependency and leaves all links unchanged; retry after recovery succeeds.
- [ ] Exercise worker once and CLI against test DB/fakes; verify idempotent second run and no secret/PII output.

**Done when:** `pytest -m integration tests/users/integration/test_account_link_reconciliation.py -q` passes when Docker is available.

## T53 — Add auth-users cross-service account lookup integration test

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-12
- **Files to create/modify:** `tests/users/integration/test_internal_service_contracts.py`
- **Depends on:** T19, T34, T35

- [ ] Run auth FastAPI app against a disposable auth test DB on a loopback-only ephemeral port (or equivalent local process fixture) with valid internal token and migrated accounts.
- [ ] Point real `HttpxAccountDirectory` at that server and verify found patient/non-patient accounts, omitted missing IDs, batch results, and `has_patient_role` interpretation.
- [ ] Verify wrong/missing service token and auth non-2xx map to `AccountDirectoryUnavailableException`; no credentials/email/secrets logged.
- [ ] Ensure fixtures clean up auth DB/server/resources and never touch normal project data.

**Done when:** `pytest -m integration tests/users/integration/test_internal_service_contracts.py -q -k "account"` passes when Docker is available.

## T54 — Add appointments-source and eligibility contract integration tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-10, FR-12; B-37 support
- **Files to create/modify:** `tests/users/integration/test_internal_service_contracts.py`
- **Depends on:** T20, T44, T50, T53

- [ ] Start a loopback HTTP stub implementing the planned appointments internal contract with valid service token; point real adapter/users app at it.
- [ ] Verify all-status/past/future list, default/asc ordering, valid empty list, malformed/partial/wrong-patient responses → 503, unavailable/non-2xx/timeout → 503, and order query validation.
- [ ] Verify users internal eligibility endpoint against real test DB and service token for active/inactive/missing patients; confirm contract requirement that future appointment creation must reject `isActive=false` and treat lookup failure as dependency failure.
- [ ] Assert no secret/PII logged or returned beyond allowed summary fields.

**Done when:** `pytest -m integration tests/users/integration/test_internal_service_contracts.py -q -k "appointments or eligibility"` passes when Docker is available.

## T55 — Document users configuration, integration contracts, and reconciliation procedure

- **Estimate:** 30 minutes
- **Functional requirements covered:** Support/configuration for FR-01 to FR-12, FR-09, FR-12
- **Files to create/modify:** `docs/configuracion.md`, `tests/infrastructure/test_documentation_contract.py`, `README.md` (only if a run/test command reference is needed)
- **Depends on:** T02, T03, T32, T48, T49

- [ ] Document Users DB reuse and fixed `users_db`, optional host/port, shared `AUTH_JWT_SECRET` and `INTERNAL_SERVICE_TOKEN` requirements/redaction, auth/appointments URLs/timeouts, and reconciliation flags.
- [ ] Document internal auth lookup and users eligibility endpoints, service-token header, non-public exposure warning, and expected appointments source contract in Spanish.
- [ ] Document manual/automatic reconciliation behavior, CLI invocation from repo root, exit codes, and that auth is never queried with user JWTs for service lookup.
- [ ] Update documentation contract tests for new users variables/sections while preserving still-valid phase-000/auth assertions.
- [ ] Do not include real secrets or personal examples in docs.

**Done when:** `pytest tests/infrastructure/test_documentation_contract.py tests/infrastructure/test_environment_contract.py -q` passes.

## T56 — Run final quality gates and scope audit

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-12
- **Files to inspect/modify only for fixes:** `services/users/`, `services/auth/` companion changes, `tests/users/`, `tests/auth/`, `.env.example`, `docs/configuracion.md`, `pyproject.toml`, `tests/infrastructure/`
- **Depends on:** T50, T51, T52, T53, T54, T55

- [ ] Run all non-integration tests.
- [ ] Run all integration tests with Docker available.
- [ ] Run Ruff check and format verification on users, auth companion changes, and tests.
- [ ] Confirm users domain imports no FastAPI/Pydantic/SQLAlchemy/httpx/PyJWT and auth still respects its layer boundaries.
- [ ] Confirm `docker-compose.yml` is unchanged and still defines only `postgres`; no gateway/frontend/secret/runtime files are pending.
- [ ] Confirm all spec well/bad scenarios W-01..W-28 and B-01..B-37 have automated coverage or documented contract coverage (including B-37 via eligibility + future appointments contract).
- [ ] Confirm no secrets, tokens, personal values, or credentials appear in logs, test output, errors, or tracked files.

**Done when:** `pytest -m "not integration" -q`, `pytest -m integration -q` (Docker available), `ruff check services/users services/auth tests/users tests/auth tests/infrastructure`, and `ruff format --check services/users services/auth tests/users tests/auth tests/infrastructure` all exit with code `0`, and `git status --short` shows no secrets or runtime artifacts.
