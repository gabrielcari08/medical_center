# Technical Plan: API Users - Patient Management

This plan defines how to implement feature `002-users-service` according to `specs/002-users-service/spec.md` and the architecture and conventions in `AGENT.md`. The request referred to `specs/002-user-service/`; the repository contains the plural directory `specs/002-users-service/`, which is the canonical location of this plan.

The implementation lives in a new internal service under `services/users/`, persists only to `users_db`, and follows the layers described in `AGENT.md`: domain, application, infrastructure, and entrypoints. All code, identifiers, database fields, and this plan are in English; comments and docstrings in the implementation will be in Spanish.

The service owns patient records and account associations. It does not own user accounts, roles, credentials, or appointment data. Two explicit integration contracts are required: companion account lookup support in `services/auth/`, and an expected appointments-source API that the future appointments service must implement. The users service also exposes internal endpoints so the appointments side can enforce the rule that inactive patients cannot receive new appointments.

## 1. Functional requirements mapped to technical modules

| Requirement | Spec references | Application / domain modules | Infrastructure / entrypoints | Verification |
|---|---|---|---|---|
| FR-01 - Register a patient, optionally linked to an existing patient account | UC-01; BR-01..BR-16, BR-25..BR-30, BR-65, BR-66; W-01..W-05, W-27; B-01..B-09, B-21..B-24 | `domain/entities/patient.py`, `domain/repositories/patient_repository.py`, `domain/services/account_directory.py`, `domain/services/reference_generator.py`, `application/dtos/patient_dtos.py`, `application/use_cases/patient/register_patient_use_case.py` | `infrastructure/db/models/patient_model.py`, `infrastructure/repositories/postgres_patient_repository.py`, `infrastructure/services/httpx_account_directory.py`, `infrastructure/services/secrets_reference_generator.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for DTO/entity/use case; API tests for 201/409/422/503; integration tests for both unique constraints and concurrent duplicate DNI |
| FR-02 - Consult a patient by identifier and patient self-consultation | UC-02; BR-24, BR-31..BR-33, BR-40..BR-42, BR-48, BR-49; W-11, W-18, W-20, W-25; B-26, B-29, B-30, B-33 | `application/use_cases/patient/get_patient_use_case.py`, `application/use_cases/patient/get_own_patient_use_case.py`, `application/dtos/patient_dtos.py` | `entrypoints/api/v1/routes/patient_router.py`, `entrypoints/api/v1/dependencies.py`, `infrastructure/services/httpx_account_directory.py` | Unit tests for staff and patient paths; API tests for 200/401/403/404; live-role verification tests for self-consultation |
| FR-03 - Search active patients by DNI, first name, and last name | UC-03; BR-41, BR-43..BR-46; W-06..W-08; B-29 | `application/use_cases/patient/search_patients_use_case.py`, `application/dtos/patient_dtos.py`, `domain/repositories/patient_repository.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for AND semantics, normalization, literal wildcard handling, and ordering; API tests for 200/401/403/422; integration test with mixed-case and inactive records |
| FR-04 - List all patients, optionally including inactive ones | UC-04; BR-41, BR-47; W-09, W-10, W-18; B-29 | `application/use_cases/patient/list_patients_use_case.py`, `domain/repositories/patient_repository.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit and API tests for default active-only list, include-inactive flag, ordering, and role restrictions |
| FR-05 - Partially modify an active patient's personal information | UC-05; BR-16, BR-20, BR-24, BR-50..BR-53, BR-65, BR-66; W-12, W-27; B-10, B-14, B-15, B-27, B-28, B-31, B-32 | `application/use_cases/patient/update_patient_use_case.py`, `application/dtos/patient_dtos.py`, `domain/entities/patient.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for `model_fields_set`, null rejection, DNI-field rejection, and inactive rejection; API tests for 200/401/403/404/409/422 |
| FR-06 - Change a patient's DNI through the admin-only flow | UC-06; BR-13, BR-16, BR-24, BR-54, BR-65, BR-66; W-13; B-11..B-13, B-27 | `application/use_cases/patient/change_patient_dni_use_case.py`, `domain/entities/patient.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for valid change, same-value behavior, and duplicates; API tests for 200/403/404/409/422; integration test for concurrent DNI claim |
| FR-07 - Deactivate a patient without deleting data | UC-07; BR-16..BR-21, BR-24, BR-66; W-17; B-16, B-17 | `application/use_cases/patient/deactivate_patient_use_case.py`, `domain/entities/patient.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for state transition and timestamp preservation; API and integration tests for historical data, link preservation, and invalid repeated deactivation |
| FR-08 - Reactivate an inactive patient | UC-08; BR-16, BR-22..BR-24, BR-66; W-19; B-18..B-20 | `application/use_cases/patient/reactivate_patient_use_case.py`, `domain/entities/patient.py` | `infrastructure/repositories/postgres_patient_repository.py`, `entrypoints/api/v1/routes/patient_router.py` | Unit tests for state transition and defensive linked-account conflict check; API tests for 200/401/403/404/409 |
| FR-09 - Link, replace, unlink, and automatically revoke patient account associations | UC-09; BR-16, BR-25..BR-32, BR-40, BR-66; W-02, W-14..W-16, W-28; B-21..B-25 | `application/use_cases/patient/link_account_use_case.py`, `application/use_cases/patient/unlink_account_use_case.py`, `application/use_cases/patient/reconcile_account_links_use_case.py`, `domain/entities/patient.py`, `domain/services/account_directory.py`, `domain/services/reference_generator.py` | `infrastructure/services/httpx_account_directory.py`, `infrastructure/services/secrets_reference_generator.py`, `infrastructure/services/link_reconciliation_worker.py`, `entrypoints/api/v1/routes/patient_router.py`, `entrypoints/cli/reconcile_account_links.py` | Unit tests for target verification, replace/unlink, opaque refs, outages, and reconciliation; API tests for 200/403/404/409/422/503; integration tests for one-to-one constraint races and worker behavior |
| FR-10 - Consult all appointments for a patient and expose internal patient eligibility | UC-10; BR-18, BR-24, BR-33, BR-37, BR-55..BR-64; W-20..W-24, W-26; B-34..B-37 | `application/use_cases/patient/get_patient_appointments_use_case.py`, `application/use_cases/patient/get_own_appointments_use_case.py`, `application/use_cases/patient/get_patient_eligibility_use_case.py`, `domain/services/appointments_directory.py` | `infrastructure/services/httpx_appointments_directory.py`, `entrypoints/api/v1/routes/patient_router.py`, `entrypoints/api/v1/routes/internal_router.py` | Unit tests with fake directories for ordering, empty results, outages, and malformed responses; API tests for 200/401/403/404/422/503; contract tests against a stub appointments source |
| FR-11 - Enforce authentication, role permissions, uniform errors, and atomic operations | BR-30, BR-34..BR-40, BR-65..BR-67; W-24; B-11, B-18, B-25..B-30 | `domain/exceptions/access_exceptions.py`, `domain/exceptions/patient_exceptions.py`, `application/use_cases/patient/*`, `application/dtos/*` | `entrypoints/api/v1/dependencies.py`, `entrypoints/api/v1/error_handlers.py`, `infrastructure/services/jwt_token_service.py` | API permission matrix tests, transaction rollback tests, error-envelope tests, and secret/PII leakage checks |
| FR-12 - Fulfill internal service integration contracts | BR-30, BR-31, BR-37, BR-60, BR-61 | Abstract ports in `domain/services/account_directory.py` and `domain/services/appointments_directory.py` | Companion internal route in `services/auth/`, users internal routes, HTTP adapters, shared internal token configuration | Contract tests for auth lookup request/response and errors; stub HTTP contract tests for appointments; internal-token tests; tests that internal paths reject user tokens and public JWTs cannot replace the service token |

Cross-cutting requirements mapped to shared modules:

- **Validation and normalization:** `application/dtos/patient_dtos.py` handles request normalization and format validation; `domain/entities/patient.py` re-enforces domain invariants independently of HTTP; use cases do not re-implement primitive checks.
- **Persistence and migrations:** `infrastructure/db/base.py`, `infrastructure/db/session.py`, `infrastructure/db/models/patient_model.py`, and `services/users/migrations/`.
- **Configuration and secrets:** `services/users/app/config.py`, root `.env.example`, `docs/configuracion.md`.
- **Companion authentication changes:** `services/auth/app/config.py`, a new internal account lookup DTO/use case/router, `PostgresUserRepository.get_by_ids`, and new auth unit/integration tests. There is no auth schema migration because lookup reads existing columns.
- **Internal service authentication:** shared `INTERNAL_SERVICE_TOKEN` sent in `X-Internal-Service-Token`; this is separate from user JWTs.
- **Automatic link reconciliation:** `ReconcileAccountLinksUseCase` plus `LinkReconciliationWorker` in the FastAPI lifespan and a manual CLI entrypoint for operations.
- **Privilege ordering:** authentication and role guards run before use-case execution and before any business read or write; missing or invalid credentials return 401 before role checks, and insufficient roles return 403 before data access.

## 2. Folder structure and files

```text
.
├── .env.example                                         # add INTERNAL_SERVICE_TOKEN placeholder
├── pyproject.toml                                       # add tests/users; make httpx a runtime dependency
├── docs/
│   └── configuracion.md                                 # document users settings, internal contracts, reconciliation
├── scripts/
│   └── start.py                                         # no Compose change; no new startup dependency for phase 000
├── services/
│   ├── __init__.py                                      # makes services a package for unambiguous imports
│   ├── auth/                                            # existing service; companion changes only
│   │   └── app/
│   │       ├── config.py                                # read INTERNAL_SERVICE_TOKEN
│   │       ├── main.py                                  # register internal_router
│   │       ├── application/
│   │       │   ├── dtos/internal_account_dtos.py
│   │       │   └── use_cases/user/lookup_accounts_use_case.py
│   │       ├── domain/
│   │       │   ├── repositories/user_repository.py      # add get_by_ids
│   │       │   └── exceptions/internal_exceptions.py    # invalid internal service token
│   │       └── entrypoints/api/v1/
│   │           ├── dependencies.py                      # require_internal_service_token
│   │           ├── error_handlers.py                    # map internal auth errors
│   │           └── routes/internal_router.py
│   └── users/
│       ├── __init__.py                                  # package marker
│       ├── alembic.ini
│       ├── migrations/
│       │   ├── env.py
│       │   ├── script.py.mako
│       │   └── versions/
│       │       └── 0001_create_patients_table.py
│       └── app/
│           ├── __init__.py
│           ├── main.py                                  # FastAPI app, routers, handlers, /health, lifespan worker
│           ├── config.py                                # Settings and derived configuration
│           ├── domain/
│           │   ├── __init__.py
│           │   ├── entities/
│           │   │   ├── __init__.py
│           │   │   └── patient.py                       # Role, PatientStatus, Patient dataclass
│           │   ├── repositories/
│           │   │   ├── __init__.py
│           │   │   └── patient_repository.py            # PatientRepository ABC and binding dataclass
│           │   ├── services/
│           │   │   ├── __init__.py
│           │   │   ├── account_directory.py             # AccountDirectory ABC and descriptor
│           │   │   ├── appointments_directory.py        # AppointmentOrder, directory ABC, summary
│           │   │   ├── clock.py                         # Clock ABC
│           │   │   ├── token_verifier.py                # TokenPayload and TokenVerifier ABC
│           │   │   └── reference_generator.py           # OpaqueReferenceGenerator ABC
│           │   └── exceptions/
│           │       ├── __init__.py
│           │       ├── access_exceptions.py             # token, forbidden, internal token errors
│           │       ├── integration_exceptions.py        # auth/appointments dependency errors
│           │       └── patient_exceptions.py            # patient business error states
│           ├── application/
│           │   ├── __init__.py
│           │   ├── dtos/
│           │   │   ├── __init__.py
│           │   │   ├── appointment_dtos.py              # appointment and eligibility output DTOs
│           │   │   └── patient_dtos.py                  # create/update/DNI/link/search/list/output DTOs
│           │   └── use_cases/
│           │       ├── __init__.py
│           │       └── patient/
│           │           ├── __init__.py
│           │           ├── register_patient_use_case.py
│           │           ├── get_patient_use_case.py
│           │           ├── get_own_patient_use_case.py
│           │           ├── search_patients_use_case.py
│           │           ├── list_patients_use_case.py
│           │           ├── update_patient_use_case.py
│           │           ├── change_patient_dni_use_case.py
│           │           ├── deactivate_patient_use_case.py
│           │           ├── reactivate_patient_use_case.py
│           │           ├── link_account_use_case.py
│           │           ├── unlink_account_use_case.py
│           │           ├── get_patient_appointments_use_case.py
│           │           ├── get_own_appointments_use_case.py
│           │           ├── get_patient_eligibility_use_case.py
│           │           └── reconcile_account_links_use_case.py
│           ├── infrastructure/
│           │   ├── __init__.py
│           │   ├── db/
│           │   │   ├── __init__.py
│           │   │   ├── base.py                          # SQLAlchemy DeclarativeBase
│           │   │   ├── session.py                       # engine/session factory helper
│           │   │   └── models/
│           │   │       ├── __init__.py
│           │   │       └── patient_model.py             # SQLAlchemy PatientModel
│           │   ├── repositories/
│           │   │   ├── __init__.py
│           │   │   └── postgres_patient_repository.py
│           │   └── services/
│           │       ├── __init__.py
│           │       ├── httpx_account_directory.py       # auth internal lookup client
│           │       ├── httpx_appointments_directory.py  # appointments source client
│           │       ├── jwt_token_service.py             # local HS256 verification
│           │       ├── link_reconciliation_worker.py    # lifespan-managed periodic task
│           │       ├── secrets_reference_generator.py   # opaque random reference
│           │       └── system_clock.py                  # UTC clock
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
│               │           ├── internal_router.py       # eligibility endpoint
│               │           └── patient_router.py        # patient/appointment endpoints
│               └── cli/
│                   ├── __init__.py
│                   └── reconcile_account_links.py
└── tests/
    ├── auth/                                            # extend existing suite for internal lookup
    │   ├── unit/
    │   │   ├── application/test_lookup_accounts_use_case.py
    │   │   ├── api/test_internal_accounts_api.py
    │   │   └── infrastructure/test_settings.py
    │   └── integration/test_internal_account_lookup.py
    ├── users/
    │   ├── conftest.py
    │   ├── unit/
    │   │   ├── domain/
    │   │   │   ├── test_patient_entity.py
    │   │   │   └── test_domain_contracts.py
    │   │   ├── application/
    │   │   │   ├── test_patient_dtos.py
    │   │   │   ├── test_register_patient_use_case.py
    │   │   │   ├── test_consult_and_search_use_cases.py
    │   │   │   ├── test_update_and_dni_use_cases.py
    │   │   │   ├── test_lifecycle_use_cases.py
    │   │   │   ├── test_account_link_use_cases.py
    │   │   │   ├── test_appointments_use_cases.py
    │   │   │   └── test_reconcile_account_links_use_case.py
    │   │   ├── infrastructure/
    │   │   │   ├── test_settings.py
    │   │   │   ├── test_jwt_token_service.py
    │   │   │   ├── test_httpx_account_directory.py
    │   │   │   ├── test_httpx_appointments_directory.py
    │   │   │   ├── test_secrets_reference_generator.py
    │   │   │   ├── test_patient_model.py
    │   │   │   └── test_link_reconciliation_worker.py
    │   │   └── api/
    │   │       ├── test_patient_registration_api.py
    │   │       ├── test_patient_consult_search_list_api.py
    │   │       ├── test_patient_modification_api.py
    │   │       ├── test_patient_lifecycle_api.py
    │   │       ├── test_account_link_api.py
    │   │       ├── test_patient_appointments_api.py
    │   │       ├── test_permissions_and_errors.py
    │   │       └── test_internal_api.py
    │   └── integration/
    │       ├── conftest.py
    │       ├── test_migrations.py
    │       ├── test_postgres_patient_repository.py
    │       ├── test_patient_flow_api.py
    │       ├── test_patient_concurrency.py
    │       ├── test_account_link_reconciliation.py
    │       └── test_internal_service_contracts.py
    └── infrastructure/                                  # update env/documentation contract tests only where phase changes
```

### File responsibilities and boundaries

- **Domain (`app/domain/`)**: no FastAPI, Pydantic, SQLAlchemy, httpx, PyJWT, or other framework imports. Contains the `Patient` dataclass and enums, repository and port abstractions, domain exceptions, and pure business invariants. The entity never knows about HTTP, database sessions, account storage, or appointment APIs.
- **Application (`app/application/`)**: Pydantic DTOs and one use-case class per operation. Use cases coordinate collaborators, pre-check uniqueness/conflicts, enforce lifecycle orchestration, and map entities to output DTOs. They do not perform primitive format validation; DTOs reject malformed HTTP input, and entities enforce invariants. Repository-level rules such as uniqueness, locking, and one-to-one link conflict remain in use cases plus persistence constraints.
- **Infrastructure (`app/infrastructure/`)**: synchronous SQLAlchemy 2.0 model/session/repository, JWT verification, httpx clients for auth and appointments, random opaque reference generation, system clock, and the reconciliation worker.
- **Entrypoints (`app/main.py`, `app/entrypoints/`)**: FastAPI routers, dependency injection, bearer extraction, role guards, service-token guard, uniform error mapping, health endpoint, worker lifespan, and reconciliation CLI.
- **Migrations (`services/users/migrations/`)**: Alembic environment reading `users_db` settings and one revision creating the `patients` table and indexes.
- **Module name isolation:** existing auth code imports its package as top-level `app`. To allow one root pytest process to load both services safely, the users service is imported as `services.users.app` from the repository root. Therefore `services/__init__.py` and `services/users/__init__.py` are added, users code uses absolute imports rooted at `services.users.app`, and `services/users` is not added to pytest's `pythonpath`. This avoids a top-level `app` package collision while preserving the mandated `services/users/app/` layout.
- **External files modified:**
  - `pyproject.toml`: add `tests/users` to `testpaths`; move `httpx` into runtime dependencies because production adapters use it; keep existing dependencies and do not add a task scheduler or queue library.
  - `.env.example`: add required `INTERNAL_SERVICE_TOKEN=change_me_internal_service_token` placeholder. `USERS_DB_USER`, `USERS_DB_PASSWORD`, `AUTH_JWT_SECRET`, and `USERS_DB_*` already exist. Optional settings with defaults are documented in `docs/configuracion.md` rather than added as mandatory `.env.example` entries, matching the auth service convention.
  - `docs/configuracion.md`: document users database reuse, shared secrets, optional integration settings, internal endpoints, worker interval, and reconciliation CLI.
  - `tests/infrastructure/test_environment_contract.py`: add `INTERNAL_SERVICE_TOKEN` to required and secret variable expectations; keep existing variables.
  - `tests/infrastructure/test_documentation_contract.py`: add users configuration assertions without removing still-valid 000 phase contracts.
- **Companion auth files modified:** as listed in the tree and detailed in section 4.6. These changes are required for this feature, not optional future work.
- **Future appointments source:** no appointments service is created by this plan. The expected internal contract and the users-side adapter are defined here; the appointments service must implement the producer side in its own feature.

### Out of scope for this plan

- Gateway routes and public exposure; these APIs are internal service APIs until the gateway feature exists.
- Docker Compose service definitions and container packaging for users or auth.
- Frontend screens and API client integration.
- Creating, cancelling, rescheduling, or storing appointments; the appointments source remains the sole owner.
- Creating, modifying, or deleting auth accounts; the users service only reads account identifiers and roles through the internal lookup contract.
- Patient self-registration, patient editing, guardianship data, clinical history, bulk operations, notifications, pagination, or per-field audit history.
- Auth role-change transactions being blocked by users-service availability; revocation is handled by live denial plus reconciliation, not by coupling auth writes to users availability.
- Cross-service distributed transactions or an event bus.

## 3. Data model and schemas

### 3.1 Database schema (`users_db`)

A single table, `patients`, owned by the existing `users_service` role. Access uses only `USERS_DB_USER` / `USERS_DB_PASSWORD`; the service never uses `POSTGRES_USER` and never connects to `auth_db` or `doctors_db`.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `INTEGER` | `GENERATED BY DEFAULT AS IDENTITY`, `PRIMARY KEY` | Auto-incremental integer required by BR-01 |
| `first_name` | `VARCHAR(255)` | `NOT NULL`, non-empty check | Trimmed before storage; no extra format restriction |
| `last_name` | `VARCHAR(255)` | `NOT NULL`, non-empty check | Trimmed before storage |
| `dni` | `VARCHAR(7)` | `NOT NULL`, unique, 7-digit check | Leading zeros are stored; normalized by trimming |
| `date_of_birth` | `DATE` | `NOT NULL` | Must be valid and not in the future; enforced at DTO/entity boundaries |
| `phone` | `VARCHAR(10)` | `NOT NULL`, 10-digit check | Trimmed before storage; not unique |
| `email` | `VARCHAR(255)` | `NOT NULL`, lower-case check | Trimmed and lower-cased before storage; not unique |
| `address` | `VARCHAR(255)` | `NOT NULL`, non-empty check | Trimmed before storage; no extra format restriction |
| `status` | `VARCHAR(10)` | `NOT NULL`, `CHECK (status IN ('active', 'inactive'))` | Mirrors `PatientStatus` |
| `linked_account_id` | `INTEGER` | `NULL`, unique, `CHECK (linked_account_id IS NULL OR linked_account_id > 0)` | Internal auth account identifier; never returned in patient JSON |
| `linked_account_ref` | `VARCHAR(64)` | `NULL`, unique | Random opaque reference returned as `linkedAccountRef`; generated on link/replace |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | `NOT NULL`, `DEFAULT now()` | Immutable creation timestamp |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | `NOT NULL`, `DEFAULT now()` | Refreshed on every effective patient record change |
| `deactivated_at` | `TIMESTAMP WITH TIME ZONE` | `NULL` | Populated only while inactive; cleared on reactivation |

Additional constraints and indexes:

- `uq_patients_dni` on `dni`: enforces uniqueness across active and inactive records and is authoritative under concurrent registration or DNI change.
- `uq_patients_linked_account_id` on `linked_account_id`: PostgreSQL permits multiple `NULL` values in a unique index while enforcing one-to-one across all records, active and inactive (BR-27).
- `uq_patients_linked_account_ref` on `linked_account_ref`: prevents reference collisions and supports integrity of the opaque public reference.
- `ck_patients_dni_format`: `dni ~ '^[0-9]{7}$'`.
- `ck_patients_phone_format`: `phone ~ '^[0-9]{10}$'`.
- `ck_patients_email_lowercase`: `email = lower(email)`.
- `ck_patients_non_empty_text`: trimmed `first_name`, `last_name`, and `address` are not empty.
- `ck_patients_linked_account_pair`: `(linked_account_id IS NULL) = (linked_account_ref IS NULL)`; both are present or both are null.
- `ck_patients_linked_account_positive`: linked account id, when present, is greater than zero.
- `ck_patients_status_deactivated`: `(status = 'active' AND deactivated_at IS NULL) OR (status = 'inactive' AND deactivated_at IS NOT NULL)`.
- `ck_patients_timestamp_order`: `updated_at >= created_at` and, when inactive, `deactivated_at >= created_at`.
- `ix_patients_name_order` on `(lower(last_name), lower(first_name), id)` to support the mandatory deterministic ordering and case-insensitive behavior. No `pg_trgm` extension or additional database extension is introduced; partial name search uses parameterized `LIKE` with escaped wildcards, and the no-pagination registry is expected to remain small enough for sequential evaluation.
- Date-of-birth future validation is not a database check because `CURRENT_DATE` is time-dependent and would make dumps/restores environment-sensitive; DTO and entity enforce it using UTC today. Email format is likewise enforced at DTO/entity boundaries; the database enforces non-null/length/lowercase guarantees.
- No physical `DELETE` repository operation exists. No audit table, no appointment columns, no credentials, and no cross-database foreign key are created.

Alembic revision `0001_create_patients_table` creates the table, identity, checks, unique constraints, and ordering index. `downgrade()` drops them. Physical database name `users_db` is fixed by convention.

### 3.2 Domain entities and value types

`app/domain/entities/patient.py` contains pure standard-library code:

- `Role(StrEnum)`: `ADMIN = "admin"`, `RECEPTIONIST = "receptionist"`, `PATIENT = "patient"`, `DOCTOR = "doctor"`. This local enum represents the role claim values consumed by this service; it does not import auth code or its database model.
- `PatientStatus(StrEnum)`: `ACTIVE = "active"`, `INACTIVE = "inactive"`.
- `@dataclass class Patient` with fields matching the table plus timestamps as `datetime | None`.
- Invariants in `__post_init__`:
  - Text fields are normalized as required: names/address/DNI/phone trimmed, email trimmed and lower-cased.
  - All personal fields are non-empty; every text field is at most 255 characters.
  - DNI matches exactly seven ASCII digits; phone matches exactly ten ASCII digits.
  - Email has a valid basic format accepted by the domain validator, no whitespace, and at most 255 characters.
  - Date of birth is a `date` not later than current UTC date.
  - Status is a `PatientStatus` member.
  - Linked account id and ref are either both absent or both present; id is positive; ref is non-empty and within 64 characters.
  - Persistence state is consistent: either unsaved (`id`, `created_at`, and `updated_at` all `None`) or persisted (`id` positive and all timestamps timezone-aware); active records have `deactivated_at is None`, and inactive records have a timezone-aware `deactivated_at`.
  - Timestamp ordering invariants from section 3.1 hold.
- Domain methods:
  - `create_new(...)`: factory-style class construction for an unsaved active patient with optional account association; timestamps remain `None` until persistence.
  - `update_personal_info(first_name, last_name, date_of_birth, phone, email, address, now)`: rejects inactive records, revalidates all resulting values, sets fields, and refreshes `updated_at`; never accepts DNI.
  - `change_dni(new_dni, now)`: validates format; allowed for active and inactive records; changes only DNI and `updated_at` (a same-value call is handled before mutation as a no-op).
  - `deactivate(now)`: raises invalid-state error when already inactive; otherwise sets status inactive, sets `deactivated_at = now`, and refreshes `updated_at`; leaves personal data and account link intact.
  - `reactivate(now)`: raises invalid-state error when already active; otherwise sets status active, clears `deactivated_at`, and refreshes `updated_at`.
  - `link_account(account_id, reference, now)`: allowed in either status; asserts positive id and valid reference; replaces current association fields and refreshes `updated_at`.
  - `unlink_account(now)`: when linked, clears both association fields and refreshes `updated_at`; when not linked, returns without changes.
- Reconciliation clears links through the repository's conditional update rather than loading and mutating an entity, so a stale snapshot can never overwrite a replacement association.
- The entity does not perform account existence/role checks, uniqueness queries, account-link conflict queries, password/token handling, or appointment retrieval. Those are application/infrastructure concerns.

Domain exceptions (`app/domain/exceptions/`):

- `patient_exceptions.py`: `InvalidPatientDataException`, `PatientAlreadyInactiveException`, `PatientAlreadyActiveException`, `PatientInactiveException`, `DuplicateDniException`, `PatientNotFoundException`, `AccountAlreadyLinkedException`, `LinkedAccountConflictException`, `AccountNotEligibleException`, `PatientNotLinkedException`, `PatientAccessRevokedException`.
- `access_exceptions.py`: `InvalidTokenException`, `TokenExpiredException`, `ForbiddenException`, `InvalidInternalServiceTokenException`.
- `integration_exceptions.py`: `AccountDirectoryUnavailableException`, `AppointmentsDirectoryUnavailableException`.

### 3.3 Domain ports

- `PatientRepository` (section 4.1) abstracts persistence and locking.
- `AccountDirectory.lookup(account_ids) -> dict[int, AccountDescriptor]` returns descriptors for every found account. `AccountDescriptor` contains `account_id: int` and `has_patient_role: bool` only; role interpretation belongs to the adapter. Missing ids are omitted from a successful response. A transport/protocol failure raises `AccountDirectoryUnavailableException`; a successful missing id is not a dependency error.
- `TokenVerifier.verify(token) -> TokenPayload` returns an immutable payload with `account_id`, local `role`, and `expires_at`; it raises `InvalidTokenException` or `TokenExpiredException` and never issues tokens.
- `AppointmentOrder(StrEnum)` lives in the domain appointments module (`ASC = "asc"`, `DESC = "desc"`) because the domain port depends on it; DTOs reuse this enum for query validation instead of defining a second one.
- `AppointmentsDirectory.list_for_patient(patient_id, order) -> list[AppointmentSummary]` returns validated summary objects. `AppointmentSummary` contains appointment id, scheduled-at timestamp, status text, doctor id, doctor full name, specialty name, and patient id. Transport/protocol/invalid-payload failures raise `AppointmentsDirectoryUnavailableException`; an empty successful response returns an empty list.
- `OpaqueReferenceGenerator.generate() -> str` produces unpredictable URL-safe text of no more than 64 characters, at least 128 bits of entropy, and no personal data.
- `Clock.now() -> datetime` returns timezone-aware UTC time.

### 3.4 Pydantic DTOs (application layer)

JSON fields use camelCase, matching the existing auth service's HTTP contract and the project's JavaScript convention. Python fields and database/domain fields remain snake_case. Request DTOs use `extra="forbid"`. Response DTOs use `from_attributes=True` or explicit mapping. No DTO exposes `linked_account_id`, database internals, credentials, tokens, or raw validation input values.

**`patient_dtos.py`**

| DTO | Fields and rules |
|---|---|
| `RegisterPatientInput` | Required `firstName`, `lastName`, `dni`, `dateOfBirth`, `phone`, `email`, `address`; optional positive integer `linkedAccountId`. Normalize text fields (trim), email trim + lower-case, reject empty/whitespace-only after normalization, enforce 255-character limits, DNI 7 ASCII digits, phone 10 ASCII digits, valid non-future date (UTC today), valid email. Unknown fields rejected. |
| `UpdatePatientInput` | Optional `firstName`, `lastName`, `dateOfBirth`, `phone`, `email`, `address`, with the same normalization/validation for supplied values. No `dni` field: `extra="forbid"` rejects any DNI key, including the same value, as a validation error. Optional fields may be omitted, but if supplied must not be `null` or empty/whitespace-only. At least one field must be present, determined using `model_fields_set`; an empty payload is rejected. |
| `ChangePatientDniInput` | Required `dni`; trim only, exact 7 ASCII digits; extra fields forbidden. |
| `LinkAccountInput` | Required positive integer `accountId`; extra fields forbidden. |
| `PatientOutput` | `id`, `firstName`, `lastName`, `dni`, `dateOfBirth` (ISO date), `phone`, `email`, `address`, `status` (`active`/`inactive`), `linkedAccountRef` (string or `null`), `createdAt`, `updatedAt`, `deactivatedAt` (UTC timestamp or `null`). Never includes internal account id. |
| `SearchPatientsQuery` | Optional `dni`, `firstName`, `lastName`. Trim supplied values; values becoming empty are treated as absent. `firstName`/`lastName` limited to 255 characters; no pagination fields are accepted. Wildcards are treated literally by the repository. |
| `ListPatientsQuery` | Optional boolean `includeInactive`, default `false`; extra query fields ignored by FastAPI unless explicitly declared, but no pagination is offered. |

**`appointment_dtos.py`**

- `AppointmentSummaryOutput`: `appointmentId`, `scheduledAt`, `status`, `doctorId`, `doctorFullName`, `specialtyName`, `patientId`. All fields required; timestamp must be timezone-aware and is serialized in UTC. Status is non-empty text, not restricted to an enum because the spec includes all statuses owned by the source.
- The appointment order query parameter uses the domain `AppointmentOrder` enum (`asc`/`desc`) rather than defining an application-layer duplicate.
- Internal eligibility DTO: `PatientEligibilityOutput` with `patientId` and `isActive`.

**Companion auth DTOs (in `services/auth`)**

- `AccountLookupInput`: `accountIds: list[int]`, at least 1 and at most 500 unique positive integers, extra fields forbidden.
- `AccountLookupItem`: `id`, `role` (existing auth `Role`).
- `AccountLookupOutput`: `accounts: list[AccountLookupItem]`, containing only found accounts, sorted by id, no email or credential fields.

Normalization decision details:

- "Strip" for first name, last name, DNI, phone, and address removes leading/trailing whitespace only. Interior spaces in names/address are preserved.
- Email is trimmed at both ends and lower-cased. Interior whitespace is not silently removed; the email validator rejects it as invalid. This matches the spec's normalization requirement without accepting malformed addresses.
- Date of birth must be a valid calendar date; "today" is evaluated in UTC. Dates after today are rejected.
- Text lengths are measured in characters after normalization and enforced at 255 for all seven text fields, including DNI and phone beyond their fixed formats.

### 3.5 Uniform error response schema

All handled domain exceptions and request validation failures use the same envelope as auth:

```json
{
  "error": {
    "code": "MACHINE_READABLE_CODE",
    "message": "Human-readable message",
    "details": [
      { "field": "phone", "message": "Phone must contain exactly 10 digits" }
    ]
  }
}
```

`details` is always present for validation errors and is empty for other errors. Validation details include only field/type/message, never submitted values, so personal data is not echoed. Unhandled exceptions return `500 INTERNAL_ERROR` with a generic message and no stack traces, SQL, URLs, tokens, or secrets.

### 3.6 Error mapping

| Condition | HTTP | Error code |
|---|---|---|
| Missing, malformed, invalid-signature, bad-claim, or wrong-role token | `401` | `INVALID_TOKEN` |
| Expired user token | `401` | `TOKEN_EXPIRED` |
| Authenticated user lacks permission for route or patient self-route | `403` | `FORBIDDEN` |
| Patient account has no linked patient record, or live account lost patient eligibility | `403` | `PATIENT_NOT_LINKED` (raised by `PatientNotLinkedException` or `PatientAccessRevokedException`) |
| Invalid or missing internal service token | `401` | `INVALID_INTERNAL_TOKEN` |
| Patient not found for a specific identifier operation | `404` | `PATIENT_NOT_FOUND` |
| Duplicate DNI on registration or admin DNI change | `409` | `DUPLICATE_DNI` |
| Target account already linked to another patient | `409` | `ACCOUNT_ALREADY_LINKED` |
| Standard modification of an inactive patient | `409` | `PATIENT_INACTIVE` |
| Deactivation of an already inactive patient | `409` | `PATIENT_ALREADY_INACTIVE` |
| Reactivation of an already active patient | `409` | `PATIENT_ALREADY_ACTIVE` |
| Reactivation conflict because linked account is reserved by another record | `409` | `LINKED_ACCOUNT_CONFLICT` |
| Account target does not exist or is not a `patient` | `422` | `INVALID_ACCOUNT_LINK` |
| DTO/query/path validation failure, including unknown fields, empty patch, DNI in patch, null fields, bad formats, invalid order value | `422` | `VALIDATION_ERROR` |
| Domain invariant violation reached outside DTO path | `422` | `INVALID_PATIENT_DATA` |
| Auth account lookup unreachable, timed out, unauthorized to auth, or returned invalid payload | `503` | `AUTH_SERVICE_UNAVAILABLE` |
| Appointments source unreachable, timed out, non-2xx, not configured, or returned invalid/partial payload | `503` | `APPOINTMENTS_SERVICE_UNAVAILABLE` |
| Unhandled server error | `500` | `INTERNAL_ERROR` |

`INVALID_ACCOUNT_LINK` deliberately combines "missing account" and "non-patient account" into one external result and generic message, avoiding unnecessary disclosure while still rejecting both cases required by B-21 and B-22.

### 3.7 Configuration schema

`services/users/app/config.py` uses `pydantic-settings` with `env_prefix="USERS_"` except where an explicit shared alias is shown. Secrets are `SecretStr`, `repr=False`, never logged, and rejected if they start with `change_me`.

| Variable | Required | Type / default | Validation and purpose |
|---|---|---|---|
| `USERS_DB_USER` | Yes | `str` | Non-empty; role owning `users_db` |
| `USERS_DB_PASSWORD` | Yes | `SecretStr` | Non-empty, no `change_me` placeholder; URL-encoded when building connection URL |
| `USERS_DB_HOST` | No | `str = "postgres"` | Non-empty |
| `USERS_DB_PORT` | No | `int = 5432` | 1 to 65535 |
| `AUTH_JWT_SECRET` | Yes | `SecretStr` via explicit alias | At least 32 characters, no placeholder; shared HS256 verification key |
| `INTERNAL_SERVICE_TOKEN` | Yes | `SecretStr` via explicit alias | At least 32 characters, no placeholder; shared service-to-service token compared in constant time |
| `USERS_AUTH_BASE_URL` | No | `str = "http://auth:8001"` | Non-empty HTTP(S) base URL after removing trailing slash; auth service internal base |
| `USERS_APPOINTMENTS_BASE_URL` | No | `str | None = None` | When set, valid HTTP(S) base URL; when unset, appointment consultation returns `503 APPOINTMENTS_SERVICE_UNAVAILABLE` |
| `USERS_AUTH_TIMEOUT_SECONDS` | No | `float = 3.0` | Greater than 0 and at most 30 |
| `USERS_APPOINTMENTS_TIMEOUT_SECONDS` | No | `float = 3.0` | Greater than 0 and at most 30 |
| `USERS_RECONCILIATION_ENABLED` | No | `bool = true` | Controls the lifespan background worker |
| `USERS_RECONCILIATION_INTERVAL_SECONDS` | No | `int = 60` | 5 to 3600; wait interval between reconciliation runs |
| `USERS_RECONCILIATION_BATCH_SIZE` | No | `int = 200` | 1 to 500; maximum account ids per auth lookup batch |

Fixed constants:

- Database name: `users_db`.
- JWT algorithm: `HS256`; issued token TTL/format is owned by auth and not reissued here.
- API prefix: `/api/v1/users`.
- Internal auth lookup path and appointments path are constants documented below.
- All persistence timestamps are UTC; date-of-birth future checks use UTC today.
- Reconciliation query batches are bounded by configuration, but no patient list/search operation is paginated.

Derived SQLAlchemy URL: `postgresql+psycopg://{encoded_user}:{encoded_password}@{host}:{port}/users_db`.

## 4. Interfaces, contracts, and signatures

### 4.1 Domain interfaces

```text
@dataclass(frozen=True)
class AccountLinkBinding:
    patient_id: int
    account_id: int

class PatientRepository(ABC):
    def get_by_id(self, patient_id: int) -> Patient | None
    def get_by_id_for_update(self, patient_id: int) -> Patient | None
    def get_by_dni(self, dni: str) -> Patient | None
    def get_by_linked_account_id(self, account_id: int) -> Patient | None
    def list_all(self, include_inactive: bool) -> list[Patient]
    def search(
        self,
        dni: str | None,
        first_name: str | None,
        last_name: str | None,
    ) -> list[Patient]
    def list_linked_accounts(self) -> list[AccountLinkBinding]
    def add(self, patient: Patient) -> Patient
    def save(self, patient: Patient) -> Patient
    def revoke_link_if_matches(
        self,
        patient_id: int,
        account_id: int,
        now: datetime,
    ) -> bool

class AccountDirectory(ABC):
    def lookup(self, account_ids: Sequence[int]) -> dict[int, AccountDescriptor]

class AppointmentsDirectory(ABC):
    def list_for_patient(
        self,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummary]

class OpaqueReferenceGenerator(ABC):
    def generate(self) -> str

class Clock(ABC):
    def now(self) -> datetime
```

Repository contract details:

- `get_by_id` returns active and inactive records.
- `get_by_id_for_update` selects the patient row with `FOR UPDATE` inside the current transaction and returns `None` if absent. All patient mutations that load then save use this lock to serialize modification, lifecycle, DNI, link, and unlink changes on the same record.
- `get_by_dni` matches exact normalized DNI across all statuses; used for friendly pre-checks and duplicate detection. The unique constraint remains authoritative.
- `get_by_linked_account_id` matches across all statuses and returns if any record reserves the account; used for pre-checks and self lookup.
- `list_all` sorts by `lower(last_name)`, `lower(first_name)`, then `id`, ascending, with no pagination; filters status unless `include_inactive` is true.
- `search` returns only active records and uses AND for supplied criteria. DNI is exact; first/last name use case-insensitive literal partial matching with escaped SQL wildcard characters. It applies the same ordering as `list_all`. Empty/absent criteria return all active records.
- `list_linked_accounts` returns pairs for every non-null internal linked account id, ordered by patient id; used by reconciliation.
- `add` persists a new unsaved patient, flushes/refreshes to populate identity and timestamps, and maps constraint violations:
  - `uq_patients_dni` to `DuplicateDniException`;
  - `uq_patients_linked_account_id` to `AccountAlreadyLinkedException`;
  - other integrity failures are unexpected errors and roll back.
- `save` persists changes to an existing record and maps `uq_patients_dni`/link violations similarly; missing target maps to `PatientNotFoundException`. It does not commit and does not create timestamps implicitly, because the entity already refreshed `updated_at`.
- `revoke_link_if_matches` executes one conditional update that clears both link columns and sets `updated_at = now` only where `id = patient_id AND linked_account_id = account_id`; it returns whether a row changed. This prevents reconciliation from clearing a replacement association created after its lookup snapshot.
- No delete method exists.

Domain exception mapping to HTTP is defined in section 3.6. Infrastructure repository exceptions are domain exceptions; the transaction boundary rolls back on every exception.

### 4.2 Use-case signatures

```text
class RegisterPatientUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        reference_generator: OpaqueReferenceGenerator,
    )
    def execute(self, data: RegisterPatientInput) -> PatientOutput

class GetPatientUseCase:
    def __init__(self, patient_repository: PatientRepository)
    def execute(self, patient_id: int) -> PatientOutput

class GetOwnPatientUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
    )
    def execute(self, account_id: int) -> PatientOutput

class SearchPatientsUseCase:
    def __init__(self, patient_repository: PatientRepository)
    def execute(self, query: SearchPatientsQuery) -> list[PatientOutput]

class ListPatientsUseCase:
    def __init__(self, patient_repository: PatientRepository)
    def execute(self, include_inactive: bool) -> list[PatientOutput]

class UpdatePatientUseCase:
    def __init__(self, patient_repository: PatientRepository, clock: Clock)
    def execute(self, patient_id: int, data: UpdatePatientInput) -> PatientOutput

class ChangePatientDniUseCase:
    def __init__(self, patient_repository: PatientRepository, clock: Clock)
    def execute(self, patient_id: int, new_dni: str) -> PatientOutput

class DeactivatePatientUseCase:
    def __init__(self, patient_repository: PatientRepository, clock: Clock)
    def execute(self, patient_id: int) -> PatientOutput

class ReactivatePatientUseCase:
    def __init__(self, patient_repository: PatientRepository, clock: Clock)
    def execute(self, patient_id: int) -> PatientOutput

class LinkAccountUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        reference_generator: OpaqueReferenceGenerator,
        clock: Clock,
    )
    def execute(self, patient_id: int, account_id: int) -> PatientOutput

class UnlinkAccountUseCase:
    def __init__(self, patient_repository: PatientRepository, clock: Clock)
    def execute(self, patient_id: int) -> PatientOutput

class GetPatientAppointmentsUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        appointments_directory: AppointmentsDirectory,
    )
    def execute(self, patient_id: int, order: AppointmentOrder) -> list[AppointmentSummaryOutput]

class GetOwnAppointmentsUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        appointments_directory: AppointmentsDirectory,
    )
    def execute(self, account_id: int, order: AppointmentOrder) -> list[AppointmentSummaryOutput]

class GetPatientEligibilityUseCase:
    def __init__(self, patient_repository: PatientRepository)
    def execute(self, patient_id: int) -> PatientEligibilityOutput

class ReconcileAccountLinksUseCase:
    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        clock: Clock,
        batch_size: int,
    )
    def execute(self) -> ReconcileResult
```

`ReconcileResult` is a dataclass with counts: bindings checked, revoked, and dependency failure status; no personal data is included in logs or result serialization.

### 4.3 Infrastructure signatures

```text
@dataclass(frozen=True)
class TokenPayload:
    account_id: int
    role: Role
    expires_at: datetime

class JwtTokenService(TokenVerifier):
    def __init__(self, secret: str)
    def verify(self, token: str) -> TokenPayload

class PostgresPatientRepository(PatientRepository):
    def __init__(self, session: Session)

class HttpxAccountDirectory(AccountDirectory):
    def __init__(
        self,
        base_url: str,
        service_token: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    )

class HttpxAppointmentsDirectory(AppointmentsDirectory):
    def __init__(
        self,
        base_url: str | None,
        service_token: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    )

class SecretsReferenceGenerator(OpaqueReferenceGenerator):
    def __init__(self, byte_length: int = 24)

class SystemClock(Clock):
    def now(self) -> datetime

class LinkReconciliationWorker:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        account_directory: AccountDirectory,
        clock: Clock,
    )
    def start(self) -> None
    def stop(self) -> None

def create_engine_and_session_factory(settings: Settings) -> tuple[Engine, sessionmaker[Session]]
```

`JwtTokenService` mirrors auth claim validation: HS256 only, required `sub`, `role`, `iat`, `exp`, map expiry to `TokenExpiredException`, all other decoding/claim/role errors to `InvalidTokenException`, map role strings to the local `Role`. No tokens are issued by users.

`HttpxAccountDirectory` sends one batch request per lookup, validates the complete response schema before returning, sends `X-Internal-Service-Token`, and maps timeouts, transport failures, non-2xx responses, invalid JSON, and invalid payloads to `AccountDirectoryUnavailableException`. Missing valid accounts are simply absent from the returned map. Uses the injected client for tests or constructs a short-lived/per-request client with the configured timeout. It closes owned clients.

`HttpxAppointmentsDirectory` returns `[]` for a valid successful empty payload; if base URL is unset, raises `AppointmentsDirectoryUnavailableException` without network access. It maps all transport/timeouts/non-2xx/invalid-payload cases to `AppointmentsDirectoryUnavailableException`, validates every item before returning any, and asserts every returned `patientId` matches the requested patient id. No HTTP retries occur in this iteration.

`SecretsReferenceGenerator` uses `secrets.token_urlsafe`, yielding 32 characters for 24 random bytes (192 bits); it never derives references from account id, DNI, or personal data.

`LinkReconciliationWorker` runs an initial reconciliation after startup and then sleeps for the configured interval, using an independent session per run and `asyncio.to_thread` so synchronous HTTP/database work does not block the event loop. It swallows and logs sanitized run failures (no PII or secrets), retries on the next interval, and stops cooperatively during lifespan shutdown. Tests disable it via settings or construct the use case directly. Multiple service replicas may run it concurrently because conditional updates and unique constraints make operations idempotent.

### 4.4 HTTP API contracts

Base prefix: `/api/v1/users`. All business endpoints are internal service endpoints and require a valid auth-issued user JWT unless marked internal-service-token. Responses are JSON with camelCase names. Static paths `/search` and `/me` must be declared before `/{patient_id}` routes; `/me/appointments` must be declared before `/{patient_id}/appointments`.

| # | Method and path | Authorization | Request | Success response | Error statuses |
|---|---|---|---|---|---|
| 1 | `POST /api/v1/users/patients` | `admin`, `receptionist` | Body: seven required personal fields plus optional `linkedAccountId`; extra fields forbidden | `201` `PatientOutput` | `401`, `403`, `409 DUPLICATE_DNI`, `409 ACCOUNT_ALREADY_LINKED`, `422 VALIDATION_ERROR`, `422 INVALID_ACCOUNT_LINK`, `503 AUTH_SERVICE_UNAVAILABLE` |
| 2 | `GET /api/v1/users/patients/search` | `admin`, `receptionist`, `doctor` | Query: optional `dni`, `firstName`, `lastName` | `200` list of `PatientOutput`, active only, ordered | `401`, `403`, `422 VALIDATION_ERROR` |
| 3 | `GET /api/v1/users/patients` | `admin`, `receptionist`, `doctor` | Query: optional `includeInactive` (default `false`) | `200` list of `PatientOutput`, ordered | `401`, `403`, `422 VALIDATION_ERROR` |
| 4 | `GET /api/v1/users/patients/me` | `patient` only | none | `200` the linked patient's `PatientOutput`, active or inactive | `401`, `403 PATIENT_NOT_LINKED`, `503 AUTH_SERVICE_UNAVAILABLE` |
| 5 | `GET /api/v1/users/patients/me/appointments` | `patient` only | Query: optional `order=desc|asc` (default `desc`) | `200` list of `AppointmentSummaryOutput` for own patient, active or inactive | `401`, `403 PATIENT_NOT_LINKED`, `422 VALIDATION_ERROR`, `503 AUTH_SERVICE_UNAVAILABLE`, `503 APPOINTMENTS_SERVICE_UNAVAILABLE` |
| 6 | `GET /api/v1/users/patients/{patient_id}` | `admin`, `receptionist`, `doctor` | Path positive integer | `200` `PatientOutput`, active or inactive | `401`, `403`, `404 PATIENT_NOT_FOUND`, `422` for non-integer/path validation |
| 7 | `PATCH /api/v1/users/patients/{patient_id}` | `admin`, `receptionist` | Body: at least one of `firstName`, `lastName`, `dateOfBirth`, `phone`, `email`, `address`; no `dni`; extra fields forbidden | `200` updated `PatientOutput` | `401`, `403`, `404`, `409 PATIENT_INACTIVE`, `422 VALIDATION_ERROR` |
| 8 | `PUT /api/v1/users/patients/{patient_id}/dni` | `admin` only | Body: `{"dni": "1234567"}` | `200` updated `PatientOutput` | `401`, `403`, `404`, `409 DUPLICATE_DNI`, `422 VALIDATION_ERROR` |
| 9 | `POST /api/v1/users/patients/{patient_id}/deactivate` | `admin`, `receptionist` | No body | `200` updated inactive `PatientOutput` | `401`, `403`, `404`, `409 PATIENT_ALREADY_INACTIVE` |
| 10 | `POST /api/v1/users/patients/{patient_id}/reactivate` | `admin` only | No body | `200` updated active `PatientOutput` | `401`, `403`, `404`, `409 PATIENT_ALREADY_ACTIVE`, `409 LINKED_ACCOUNT_CONFLICT` |
| 11 | `PUT /api/v1/users/patients/{patient_id}/account-link` | `admin`, `receptionist` | Body: `{"accountId": 123}` | `200` updated `PatientOutput` with new/existing `linkedAccountRef`; same valid account is idempotent no-op | `401`, `403`, `404`, `409 ACCOUNT_ALREADY_LINKED`, `422 VALIDATION_ERROR`, `422 INVALID_ACCOUNT_LINK`, `503 AUTH_SERVICE_UNAVAILABLE` |
| 12 | `DELETE /api/v1/users/patients/{patient_id}/account-link` | `admin`, `receptionist` | No body | `200` updated `PatientOutput` with `linkedAccountRef: null`; already unlinked is idempotent no-op | `401`, `403`, `404` |
| 13 | `GET /api/v1/users/patients/{patient_id}/appointments` | `admin`, `receptionist`, `doctor` | Query: optional `order=desc|asc` (default `desc`) | `200` list of all appointment summaries for patient, active or inactive | `401`, `403`, `404 PATIENT_NOT_FOUND`, `422 VALIDATION_ERROR`, `503 APPOINTMENTS_SERVICE_UNAVAILABLE` |
| 14 | `GET /health` | Public internal health probe | none | `200` `{"status": "ok"}` | - |

Internal endpoint under the same service, protected by service token instead of user JWT:

| # | Method and path | Authorization | Request | Success response | Error statuses |
|---|---|---|---|---|---|
| 15 | `GET /api/v1/users/internal/patients/{patient_id}/eligibility` | `X-Internal-Service-Token` valid | Path positive integer | `200` `{"patientId": 123, "isActive": true|false}` | `401 INVALID_INTERNAL_TOKEN`, `404 PATIENT_NOT_FOUND`, `422` for invalid path |

Notes:

- This endpoint exposes existence and active/inactive state only. The future appointments service must require `isActive=true` before creating a new appointment and reject the creation when false, implementing B-37 without users service owning appointment creation. The appointments source must treat eligibility check failures as dependency failures, not as permission to create.
- `/patients/me` and `/patients/me/appointments` are available only to `patient`; staff use identifier routes. A patient attempting any staff route, including search/list/path-by-id, receives 403.
- Standard staff role authorization uses the token `role` claim as in auth. For patient self routes, the service additionally performs a live account lookup because BR-31 requires immediate denial after the linked account loses the `patient` role, even while an old token remains within its 60-minute lifetime.
- All routes except health are internal endpoints; the future gateway must not expose `/internal/` routes. Internal service tokens are never accepted as user authentication for patient routes, and user JWTs are never accepted on `/internal/` routes.
- Missing/invalid tokens are checked before business reads and before request validation outcomes whenever FastAPI dependency resolution allows; route-level dependency ordering is: bearer extraction/verification, role guard, then DTO/use-case execution. Unauthenticated requests never cause data disclosure or writes.
- `PATCH` with `dni` is rejected as an unknown/forbidden field even if the submitted DNI equals the stored value; admins must use the separate DNI route.
- DNI change to the patient's current value is an idempotent success with no timestamp or data change; a value belonging to another record is `409 DUPLICATE_DNI`.
- `account-link` replace works in either patient status. `DELETE` clears both link columns and refreshes `updated_at` only if a link existed; otherwise the representation is returned unchanged and no timestamp is refreshed.
- When the live account role is no longer `patient`, a self-route is denied with `403 PATIENT_NOT_LINKED` without revealing patient data. It does not itself persist a link clear; the periodic reconciler performs durable revocation. This avoids committing a mutation on an error path while still denying access immediately.

Example patient response:

```json
{
  "id": 42,
  "firstName": "Maria",
  "lastName": "Lopez",
  "dni": "0012345",
  "dateOfBirth": "1988-03-15",
  "phone": "5551234567",
  "email": "maria.lopez@example.com",
  "address": "Main Street 100",
  "status": "active",
  "linkedAccountRef": "J7xQ2mYh1v9pK3sN8cT0bR4w",
  "createdAt": "2026-01-10T12:00:00+00:00",
  "updatedAt": "2026-01-10T12:00:00+00:00",
  "deactivatedAt": null
}
```

Example appointment response item:

```json
{
  "appointmentId": 9001,
  "scheduledAt": "2026-02-20T15:30:00+00:00",
  "status": "scheduled",
  "doctorId": 7,
  "doctorFullName": "Ana Torres",
  "specialtyName": "Cardiology",
  "patientId": 42
}
```

### 4.5 Dependency injection signatures

```text
bearer_scheme = HTTPBearer(auto_error=False)

def get_settings() -> Settings
def get_db_session(settings: Settings) -> Iterator[Session]
def get_patient_repository(session: Session) -> PatientRepository
def get_token_service(settings: Settings) -> TokenVerifier
def get_current_token_payload(
    credentials: HTTPAuthorizationCredentials | None,
    token_service: TokenVerifier,
) -> TokenPayload
def require_admin(payload: TokenPayload) -> TokenPayload
def require_staff(payload: TokenPayload) -> TokenPayload
def require_mutation_staff(payload: TokenPayload) -> TokenPayload
def require_patient(payload: TokenPayload) -> TokenPayload
def require_internal_service_token(
    header_token: str | None,
    settings: Settings,
) -> None
def get_account_directory(settings: Settings) -> AccountDirectory
def get_appointments_directory(settings: Settings) -> AppointmentsDirectory
def get_reference_generator() -> OpaqueReferenceGenerator
def get_clock() -> Clock
```

- `get_db_session` mirrors auth: begin a transaction, yield the session, commit on successful return, roll back on any `BaseException`, close session and dispose engine.
- `require_staff` allows `admin`, `receptionist`, `doctor`; `require_mutation_staff` allows `admin`, `receptionist`; `require_admin` allows only `admin`; `require_patient` allows only `patient` and does not itself resolve a link.
- `require_internal_service_token` reads `X-Internal-Service-Token`, rejects missing/empty values, and compares using constant-time comparison after checking configuration. It never uses user JWT dependencies.
- Use-case provider functions construct use cases with injected abstract collaborators. API tests override these providers with fakes; no business logic is placed in dependencies.
- The `appointments_directory` dependency exists even when configured without a base URL; it is safe to construct and turns calls into explicit dependency errors.

### 4.6 Companion auth contract and required auth changes

Users never reads `auth_db`. The auth service must expose:

```text
POST /api/v1/auth/internal/accounts/lookup
Header: X-Internal-Service-Token: <INTERNAL_SERVICE_TOKEN>
Request body: {"accountIds": [1, 2, 3]}
Response 200: {"accounts": [{"id": 1, "role": "patient"}]}
```

Contract:

- Protected by `INTERNAL_SERVICE_TOKEN`; accepts no user JWT as a substitute.
- `accountIds` contains 1 to 500 unique positive integers; invalid/extra fields return the auth uniform validation error (`422`).
- Missing internal token and wrong/missing header token return `401` with a distinct internal-token error code; do not reveal configured token values.
- Looks up all requested ids in one query and returns existing accounts sorted by id; absent ids are omitted. Response includes only `id` and `role`; never email, password hash, timestamps, or other profile fields.
- Successful lookup is `200` even when no ids are found (with `accounts: []`). Database failures are generic `500`.
- No public exposure through the future gateway; this route is internal-only.
- The response shape is a versioned internal contract consumed by `HttpxAccountDirectory`.

Required auth modifications:

1. `services/auth/app/config.py`: add an `internal_service_token` `SecretStr` field read from explicit env alias `INTERNAL_SERVICE_TOKEN`, minimum 32 chars, reject `change_me` placeholder, no representation leak. This is required whenever auth app settings load; update `.env.example`, docs, and auth unit/integration test env fixtures.
2. `services/auth/app/domain/repositories/user_repository.py` and `PostgresUserRepository`: add `get_by_ids(user_ids: Sequence[int]) -> list[User]`, one parameterized query, no ordering guarantee required from repository but use case sorts.
3. `services/auth/app/application/dtos/internal_account_dtos.py`: define `AccountLookupInput`, `AccountLookupItem`, `AccountLookupOutput`.
4. `services/auth/app/application/use_cases/user/lookup_accounts_use_case.py`: validate/bound ids at DTO, call repository, return sorted summaries; no credentials.
5. `services/auth/app/domain/exceptions/internal_exceptions.py` or existing auth exceptions module: add `InvalidInternalServiceTokenException` with a stable code mapped to `401 INVALID_INTERNAL_TOKEN`.
6. `services/auth/app/entrypoints/api/v1/dependencies.py`: add `require_internal_service_token` using `hmac.compare_digest`; read token from `X-Internal-Service-Token`.
7. `services/auth/app/entrypoints/api/v1/routes/internal_router.py`: expose the lookup route under `/api/v1/auth/internal`; register in `main.py`.
8. `services/auth/app/entrypoints/api/v1/error_handlers.py`: map the internal-token exception; existing auth errors remain unchanged.
9. Extend auth tests and auth integration tests for DTO validation, successful/missing ids, no sensitive fields, bad/missing service token, and repository query.

No auth schema migration is needed. The auth service still owns role changes; it does not call users synchronously, so role assignment is not made unavailable by users-service outages.

### 4.7 Expected appointments source contract

The appointments source does not exist in this repository yet. The users service consumes this internal contract from the future appointments service; its own adapter must not create or modify appointments:

```text
GET {USERS_APPOINTMENTS_BASE_URL}/api/v1/appointments/internal/patients/{patient_id}?order=asc|desc
Header: X-Internal-Service-Token: <INTERNAL_SERVICE_TOKEN>
Response 200:
{
  "appointments": [
    {
      "appointmentId": 9001,
      "scheduledAt": "2026-02-20T15:30:00+00:00",
      "status": "scheduled",
      "doctorId": 7,
      "doctorFullName": "Ana Torres",
      "specialtyName": "Cardiology",
      "patientId": 42
    }
  ]
}
```

Contract requirements for the future source:

- It must return all appointments for the patient across past/future dates and all statuses, with no filters or pagination other than the requested ordering.
- It must verify the internal service token and must not be exposed publicly.
- It must return a successful empty `appointments` list when the patient has no appointments.
- Any source failure, malformed item, missing required summary field, or patient id mismatch causes the users service to return `503 APPOINTMENTS_SERVICE_UNAVAILABLE`; never an empty list or partial list.
- Appointment creation in the future source must call the users eligibility endpoint and reject inactive patients (B-37). Users service exposes the status; no appointment data is copied into `users_db`.

The users application defensively sorts the validated full list by `scheduledAt` and then `appointmentId` using the requested `asc`/`desc` order, so the result order is deterministic even if a source ignores the query parameter.

### 4.8 Runtime, migration, and CLI contract

- **Migrations:** from repository root, `alembic -c services/users/alembic.ini upgrade head` using `USERS_DB_*` settings. `migrations/env.py` imports settings from `services.users.app.config`. Downgrade drops `patients`.
- **Application import path:** from repository root, `uvicorn services.users.app.main:app --host 0.0.0.0 --port 8002` (port convention for internal users service; no Compose service in this plan). `app.main:app` exists for direct service-local invocation when the service directory is placed on path only if package imports are configured consistently; the canonical import is `services.users.app.main:app`.
- **Lifespan:** starts the reconciliation worker only when enabled; shuts it down cleanly. Health stays independent of auth/appointments availability; appointment and link operations surface dependency failures explicitly.
- **Manual reconciliation CLI:** from repository root, `python -m services.users.app.entrypoints.cli.reconcile_account_links`. Exit codes: `0` completed (including zero revocations), `2` configuration/validation error, `3` auth dependency unavailable, `1` unexpected/database error. Never prints tokens, secrets, or personal fields. A scheduler may invoke it instead of the in-process worker; both call the same use case.
- **Startup/seeding:** no seed data, no automatic migration execution, no appointment data, no credentials.

## 5. Main algorithms and pseudocode

### 5.1 Registration (UC-01, FR-01)

```text
register(data):
    if patient_repository.get_by_dni(data.dni) is not None:
        raise DuplicateDniException

    link_id = None
    link_ref = None
    if data.linkedAccountId is present:
        existing_link = patient_repository.get_by_linked_account_id(data.linkedAccountId)
        if existing_link is not None:
            raise AccountAlreadyLinkedException

        accounts = account_directory.lookup([data.linkedAccountId])
        descriptor = accounts.get(data.linkedAccountId)
        if descriptor is None or not descriptor.has_patient_role:
            raise AccountNotEligibleException

        link_id = data.linkedAccountId
        link_ref = reference_generator.generate()

    patient = Patient.create_new(
        first_name=data.firstName,
        last_name=data.lastName,
        dni=data.dni,
        date_of_birth=data.dateOfBirth,
        phone=data.phone,
        email=data.email,
        address=data.address,
        linked_account_id=link_id,
        linked_account_ref=link_ref,
    )
    persisted = patient_repository.add(patient)
    return to_patient_output(persisted)
```

- DTO has already normalized/validated all fields. Entity construction rechecks invariants.
- DNI and existing-link pre-checks provide friendly failures; unique constraints decide races and map to domain errors.
- Auth lookup happens before any patient insert; an auth failure causes no patient row. If account verification succeeds but a concurrent transaction claims DNI/account first, add fails and the whole transaction rolls back.
- No auth account is created or modified. `linked_account_ref` is random and unrelated to credentials.

### 5.2 Standard partial modification (UC-05, FR-05)

```text
update_patient(patient_id, data):
    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException

    if patient.status is PatientStatus.INACTIVE:
        raise PatientInactiveException

    now = clock.now()
    resulting = merge(patient current fields, only fields actually supplied in data)
    patient.update_personal_info(
        first_name=resulting.first_name,
        last_name=resulting.last_name,
        date_of_birth=resulting.date_of_birth,
        phone=resulting.phone,
        email=resulting.email,
        address=resulting.address,
        now=now,
    )
    saved = patient_repository.save(patient)
    return to_patient_output(saved)
```

- DTO ensures at least one field is supplied, rejects null/empty supplied fields, rejects DNI/unknown keys, and normalizes supplied values. Omitted fields are not passed for merge and remain unchanged.
- The row lock serializes modification with deactivation, DNI change, linking, and other modifications. If modification fails validation or state, no fields have been changed and the transaction rolls back.
- Entity refreshes `updated_at` only on successful change; DNI, status, and account link remain unchanged.

### 5.3 Administrative DNI change (UC-06, FR-06)

```text
change_dni(patient_id, new_dni):
    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException

    if new_dni == patient.dni:
        return to_patient_output(patient)

    owner = patient_repository.get_by_dni(new_dni)
    if owner is not None:
        raise DuplicateDniException

    patient.change_dni(new_dni, clock.now())
    try:
        saved = patient_repository.save(patient)
    except DuplicateDniException:
        raise
    return to_patient_output(saved)
```

- Works for active and inactive patients; only DNI and `updated_at` change.
- The unique constraint arbitrates concurrent claims; loser rolls back and receives duplicate error (B-12, BR-14).
- Same-value request is an idempotent no-op without timestamp refresh; any other existing DNI in active/inactive records is rejected.

### 5.4 Deactivation and reactivation (UC-07/UC-08, FR-07/FR-08)

```text
deactivate(patient_id):
    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException
    if patient.status is PatientStatus.INACTIVE:
        raise PatientAlreadyInactiveException
    patient.deactivate(clock.now())
    saved = patient_repository.save(patient)
    return to_patient_output(saved)

reactivate(patient_id):
    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException
    if patient.status is PatientStatus.ACTIVE:
        raise PatientAlreadyActiveException
    if patient.linked_account_id is not None:
        owner = patient_repository.get_by_linked_account_id(patient.linked_account_id)
        if owner is not None and owner.id != patient.id:
            raise LinkedAccountConflictException
    patient.reactivate(clock.now())
    saved = patient_repository.save(patient)
    return to_patient_output(saved)
```

- Deactivation preserves all personal fields, linked account fields, and historical association; no auth call or auth modification occurs.
- The defensive reactivation conflict check handles any pre-existing inconsistent duplicate reservation (normally impossible under the unique constraint) and leaves the patient inactive on conflict.
- Deactivating already inactive and reactivating already active are invalid-state errors, not no-ops.
- Row locks serialize lifecycle transitions with modifications and link changes.

### 5.5 Link, replace, and unlink account (UC-09, FR-09)

```text
link_account(patient_id, account_id):
    # Confirm patient exists before external verification, preventing unnecessary lookups.
    if patient_repository.get_by_id(patient_id) is None:
        raise PatientNotFoundException

    accounts = account_directory.lookup([account_id])
    descriptor = accounts.get(account_id)
    if descriptor is None or not descriptor.has_patient_role:
        raise AccountNotEligibleException

    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException

    if patient.linked_account_id == account_id:
        return to_patient_output(patient)   # idempotent, no reference/timestamp change

    owner = patient_repository.get_by_linked_account_id(account_id)
    if owner is not None and owner.id != patient.id:
        raise AccountAlreadyLinkedException

    patient.link_account(account_id, reference_generator.generate(), clock.now())
    saved = patient_repository.save(patient)
    return to_patient_output(saved)

unlink_account(patient_id):
    patient = patient_repository.get_by_id_for_update(patient_id)
    if patient is None:
        raise PatientNotFoundException
    if patient.linked_account_id is not None:
        patient.unlink_account(clock.now())
        saved = patient_repository.save(patient)
        return to_patient_output(saved)
    return to_patient_output(patient)
```

- Verification occurs before taking the row lock so slow auth responses do not extend lock duration. A role change immediately after verification is caught by the reconciliation worker; patient self-access is denied live immediately.
- Replacing account A with B verifies B, checks no other record owns B, changes both internal id and public opaque ref, and updates timestamp. Account A becomes free for later assignment because only the patient held it.
- Two concurrent links/replacements to the same account on different patients are resolved by `uq_patients_linked_account_id`; one transaction rolls back with `ACCOUNT_ALREADY_LINKED`.
- Concurrent link operations on the same patient serialize on the patient row lock.
- Link/replace/unlink are permitted in active or inactive patient state. Removing a link leaves personal data and status unchanged; only link fields and `updated_at` change when a link existed.
- If account verification fails or target is invalid, no patient creation/link mutation occurs.

### 5.6 Patient self-consultation and live revocation check (UC-02, FR-02/FR-09)

```text
resolve_linked_patient(account_id):
    patient = patient_repository.get_by_linked_account_id(account_id)
    if patient is None:
        raise PatientNotLinkedException

    accounts = account_directory.lookup([account_id])
    descriptor = accounts.get(account_id)
    if descriptor is None or not descriptor.has_patient_role:
        raise PatientAccessRevokedException   # 403, no patient data returned

    return patient

get_own_patient(account_id):
    patient = resolve_linked_patient(account_id)
    return to_patient_output(patient)
```

- If account lookup is unavailable, the exception is `AUTH_SERVICE_UNAVAILABLE` (503), failing closed without patient data.
- The live check uses the current auth role, not only the token's `role` claim. Even if an old patient token is still valid, loss of the patient role denies self-access immediately.
- A linked patient can read its own record in either status, including inactive (W-20).
- Self routes do not mutate on denial; the periodic reconciler persists link revocation. If a role change remains in effect, the next reconciliation clears the link and later restoration of the role requires staff to link again (BR-31).
- No search/list endpoints are reachable with patient role; staff routes are forbidden before data access.

### 5.7 Search and list queries (UC-03/UC-04, FR-03/FR-04)

```text
search(query):
    term_dni = normalized(query.dni) or None
    term_first = normalized(query.firstName) or None
    term_last = normalized(query.lastName) or None
    patients = patient_repository.search(term_dni, term_first, term_last)
    return [to_patient_output(p) for p in patients]

list_patients(include_inactive):
    patients = patient_repository.list_all(include_inactive)
    return [to_patient_output(p) for p in patients]
```

Repository query semantics:

- Base filter always `status = 'active'` for search, regardless of criteria.
- If DNI criterion supplied: `dni = :dni`.
- If first name supplied: `lower(first_name) LIKE '%' || escape_like(lower(:first_name)) || '%' ESCAPE '\'`.
- If last name supplied: same partial literal matching.
- Criteria combine with `AND`; a query with all absent returns all active.
- All search/list results order by `lower(last_name) ASC, lower(first_name) ASC, id ASC`; no pagination, no limit, no count wrapper.
- List with `include_inactive=false` filters active; true omits the status filter. Inactive records are never returned by search even if matching.
- Wildcards `%` and `_` in user input are escaped and treated literally; SQL parameters prevent injection.
- No matches returns `[]` with success 200.

### 5.8 Appointments consultation (UC-10, FR-10)

```text
get_patient_appointments(patient_id, order):
    patient = patient_repository.get_by_id(patient_id)
    if patient is None:
        raise PatientNotFoundException
    items = appointments_directory.list_for_patient(patient_id, order)
    sorted_items = stable_sort(
        items,
        key=(scheduled_at, appointment_id),
        descending=(order == DESC),
    )
    return [to_appointment_output(item) for item in sorted_items]

get_own_appointments(account_id, order):
    patient = resolve_linked_patient(account_id)
    items = appointments_directory.list_for_patient(patient.id, order)
    sorted_items = stable_sort(... same ...)
    return [to_appointment_output(item) for item in sorted_items]
```

- For staff, local existence check occurs before the external call; a missing patient returns 404 without propagating appointments source availability. An inactive patient still succeeds.
- For patient, live link/role check occurs before source call; no link or revoked role returns 403 with no data. Own inactive record still succeeds.
- Order query DTO accepts only `asc`/`desc`; any other value returns `422 VALIDATION_ERROR` before any patient/source access.
- Adapter returns all source items and validates complete payload. Any transport/timeout/non-2xx/protocol error raises explicit dependency error and maps to 503; successful empty is `[]`.
- Source is never asked to paginate/filter statuses; users service does not cache, create, cancel, or modify appointments.
- Sort is applied after full retrieval, so ordering is guaranteed regardless of source behavior; `appointmentId` is a deterministic tiebreaker.

### 5.9 Eligibility endpoint (FR-10, B-37)

```text
get_eligibility(patient_id):
    patient = patient_repository.get_by_id(patient_id)
    if patient is None:
        raise PatientNotFoundException
    return {patientId: patient.id, isActive: patient.status is ACTIVE}
```

- Requires valid `X-Internal-Service-Token`; user JWTs are ignored/rejected as missing service token.
- No personal data beyond id and active flag is returned.
- Future appointments creation must call this endpoint before writing and treat `isActive=false` as a business rejection, not a successful creation; dependency failures must not be interpreted as eligible.

### 5.10 Reconciliation algorithm and background loop (BR-31)

```text
reconcile_account_links():
    bindings = patient_repository.list_linked_accounts()
    accounts_by_id = {}
    for chunk in chunks(bindings.account_ids, batch_size):
        # Any exception propagates; no revocations are applied yet.
        accounts_by_id.update(account_directory.lookup(chunk))

    now = clock.now()
    pending_revocations = []
    for binding in bindings:
        descriptor = accounts_by_id.get(binding.account_id)
        if descriptor is None or not descriptor.has_patient_role:
            pending_revocations.append(binding)

    revoked = 0
    for binding in pending_revocations:
        if patient_repository.revoke_link_if_matches(
            binding.patient_id,
            binding.account_id,
            now,
        ):
            revoked += 1
    return ReconcileResult(
        checked=len(bindings),
        revoked=revoked,
        dependency_failed=False,
    )
```

- Perform all account lookups before applying any revocation in the run. If any batch lookup fails, no link is cleared by that run; the worker logs a sanitized error and retries next interval. This preserves atomic batch behavior and avoids treating outage as role loss.
- A successful lookup response omitting an account is interpreted as absent/non-patient and leads to revocation; malformed responses are dependency errors, not omissions.
- Conditional update protects against races: if a patient's link was replaced after the snapshot, the observed id no longer matches and nothing is cleared. If already cleared, row count is zero.
- Each actual revocation clears internal id and opaque ref and refreshes `updated_at`; personal data and status are untouched.
- Worker loop:

```text
run_forever():
    while not stopped:
        try:
            use_case.execute()
        except Exception:
            log_sanitized_failure()
        wait(interval_seconds) unless stopped
```

- FastAPI lifespan starts the loop in a background task using a dedicated session per run; shutdown signals stop and awaits task cancellation.
- The manual CLI invokes the same use case once and translates outcomes to exit codes. It is safe to run concurrently with the worker or multiple service replicas.

### 5.11 Transaction boundary and error translation

```text
get_db_session(settings):
    session = session_factory()
    try:
        session.begin()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
    finally:
        session.close()
        dispose_engine_if_owned()
```

- Repositories use `flush()`/`refresh()` as needed for generated identity/timestamps and never commit.
- All exceptions, including domain validation/conflict errors and dependency errors, trigger rollback; thus rejected operations leave no partial changes (BR-66).
- Each existing/created row mutation loads with `FOR UPDATE`; reads do not lock.
- Auth/appointments HTTP calls are made outside long row-lock windows where possible. Reconciliation does lookups before applying clears; link verification occurs before taking the patient row lock.
- External calls are never converted into empty domain results. They propagate as explicit dependency exceptions, mapped centrally to 503.

## 6. Key technical decisions and discarded alternatives

| Decision | Chosen approach | Discarded alternative | Rationale |
|---|---|---|---|
| Service placement and ownership | New `services/users/` with dedicated `users_db`, synchronous SQLAlchemy, Alembic, Clean Architecture layers | Adding patients to auth service/`auth_db` or a shared schema | Matches `AGENT.md`, service ownership, and existing auth isolation |
| Python package naming | Import users as `services.users.app` by making `services`/`services/users` packages; keep top-level `app` for auth | Adding both `services/auth` and `services/users` to pytest `pythonpath` | Both services would expose a top-level `app` package and one suite would import the other's modules in the same pytest process |
| JWT handling | Verify auth-issued HS256 JWTs locally in users using shared `AUTH_JWT_SECRET` and local claims validation | Calling auth `/me` for every request | Keeps staff authorization stateless and affordable while retaining the same token contract as auth |
| Patient live authorization | Additional live auth lookup on every `/patients/me` operation | Trusting only the JWT role claim | BR-31 requires immediate denial after role loss even before token expiry; fails closed on auth outage |
| Staff role authority | Staff permission checks use token role claim | Live lookup of every staff account on every request | Mirrors auth plan's stateless model and avoids coupling all staff operations to auth availability; deliberate scope boundary |
| Auth lookup for links | Internal batch `POST /api/v1/auth/internal/accounts/lookup` with service token | Reading `auth_db` directly, calling admin user list with a minted admin JWT, or one request per id | Preserves database isolation, least data exposure, supports batch reconciliation, and relies on auth ownership |
| Internal authentication | Shared `INTERNAL_SERVICE_TOKEN` in `X-Internal-Service-Token`, constant-time comparison | Reusing user JWTs, mTLS, signed service JWTs, or network-only trust | Existing stack has no service identity infrastructure; a shared high-entropy env secret is simple, explicit, and works both directions with auth/appointments |
| Account identity storage | Store internal positive integer `linked_account_id` plus random opaque `linked_account_ref` returned publicly | Returning raw account id to clients; deriving ref from account id or HMAC | Spec requests opaque optional reference; random ref prevents exposing auth id and avoids new key management for HMAC derivation |
| One-to-one account link | Database unique nullable `linked_account_id` across all statuses + application pre-check | Application-only check, partial unique index limited to active, or a join table | DB constraint handles races and preserves historical reservation; nullable unique permits many unlinked patients in PostgreSQL |
| Account role change revocation | Periodic batch reconciliation worker/CLI plus live self-access check | Lazy check only on patient request; blocking auth role writes through synchronous callback; event bus/outbox | Meets automatic revocation with existing auth contract without making auth writes depend on users availability or introducing infrastructure; live check closes the token-staleness window for access. A role transition reversed within one interval before any observation is a bounded residual risk of polling and would require a future auth event stream to eliminate |
| Opaque ref lifecycle | Generate new random ref on each new link/replace; clear on unlink/revocation | Deterministic ref reused across relinks | Prevent stale references from colliding across relationships and keep data unlinkable to auth ids |
| DNI uniqueness | Application pre-check plus DB unique constraint over all rows | Checking only active patients or relying only on pre-check | Directly enforces BR-11/B-14 under concurrency |
| Race control | `SELECT ... FOR UPDATE` on patient row for mutations plus unique constraints for cross-row claims | Serializing all writes with advisory locks/table locks or relying only on optimistic retries | Row-local locking is sufficient for lifecycle/update serialization; unique constraints handle DNI/account claims with minimal contention |
| Standard modification DNI | Reject any `dni` field in the patch DTO via `extra="forbid"` | Silently ignore DNI, allow same DNI, or reject only changed values in use case | Matches the clarified separate admin DNI flow and makes misuse explicit with 422 regardless of role |
| DNI administrative flow status | Allowed for active and inactive patients; same current DNI is a successful no-op | Only active patients or always reject same DNI as duplicate | BR-54 permits inactive correction and uniqueness should exclude self; no-op is idempotent and harmless |
| Partial update semantics | Pydantic tracks supplied fields with `model_fields_set`; supplied null/empty rejected; at least one field required | Using `exclude_unset` with nullable fields that treat `null` as omission | Required fields cannot be cleared, and an empty request must be distinguishable from omitted fields |
| Normalization and validation ownership | DTO normalizes/formats HTTP input; entity rechecks invariants; use cases do not duplicate primitives | Performing format checks in use cases or trusting only HTTP DTO | Aligns with `AGENT.md` boundaries and keeps domain safe for non-HTTP invocation |
| Patient status storage | `VARCHAR(10)` with `PatientStatus` `StrEnum` and DB check | PostgreSQL native enum | Easier migrations and consistent with auth's enum strategy; checked at DTO/entity/database layers |
| Timestamps | UTC timezone-aware `TIMESTAMPTZ`; creation DB-generated, updates via injected UTC clock; `updated_at` on every effective change | Local time/naive timestamps or audit table | Matches auth convention, testable clock, and spec timestamp semantics without full audit history |
| Lifecycle and deletion | Status + `deactivated_at`; no repository delete operation | Soft-delete flag without timestamp, or physical deletion | BR-17 retention and historical integrity require indefinite preservation and timestamp semantics |
| Search implementation | Parameterized active-only query with escaped literal partial `LIKE`, case-insensitive lower(), AND semantics, deterministic lower-name/id ordering | PostgreSQL full-text/trigram extension, ILIKE without escaping, paginated results | No extension allowed by infrastructure baseline; no pagination requested; literal escaping prevents wildcard surprises |
| Sorting semantics | Case-insensitive lower-case name ordering with id tiebreaker | Raw database collation ordering dependent on cluster locale | Provides deterministic, predictable alphabetic order across deployments |
| Patient existence vs appointments errors | Local 404 check before external call; source failures always 503; valid empty returns 200 [] | Treating source 404/empty as patient not found or source error as empty | Spec requires distinguishing not found, no appointments, and source outage; never mask dependency failures as success |
| Appointment ownership | No appointments table; HTTP adapter to source; full-list validation and defensive sorting | Storing appointment copies in users_db or joining databases | Preserves source ownership and avoids stale replicated data |
| Inactive patient appointment block | Users exposes internal eligibility endpoint; future appointments source must enforce before creating | Only documenting the rule, or letting users create appointments | B-37 must be enforceable by the system component that creates appointments without moving lifecycle ownership; endpoint is minimal and service-token protected |
| Error envelope | Reuse auth-style uniform code/message/details with distinct domain codes | FastAPI default `detail` or returning raw exception text | One client contract, distinguishable BR-67 categories, and no PII/secret leakage |
| JSON naming | camelCase JSON fields across users/auth contracts, snake_case Python/domain/DB | snake_case JSON everywhere | Consistent with auth service, frontend JS convention, and existing leader contract style; mapping is explicit in DTOs |
| Reconciliation conversion on outage | Fail whole run before applying any clears; no revocation on auth failure | Clearing links when lookup fails or partially applying before all chunks succeed | Dependency outage must never falsely revoke associations; retry is safe |
| Reconciliation target | In-process lifespan worker plus manual CLI using same use case | External scheduler only or background thread with implicit global state | Satisfies automatic operation out of the box while retaining an operational fallback; injected collaborators and disable flag keep tests deterministic |
| Module support for HTTP client | `httpx` as runtime dependency with injected client | `requests` or ad hoc urllib calls | Stack already includes `httpx`; supports timeouts, test transports, and uniform error handling |
| Test isolation | Unit/API tests use fakes and dependency overrides; real PostgreSQL only under integration marker | Requiring Docker/Postgres for all tests or hitting live services | Keeps default suite fast while retaining constraint/race/migration coverage like auth |
| Deployment scope | Runnable internal FastAPI app and migration/CLI contracts; no Compose or gateway wiring | Adding users services to shared Compose now | Preserves phase-000 infrastructure contract and follows existing auth plan boundary |

## 7. Test strategy

### 7.1 Unit tests (default run, no Docker, no network)

Location: `tests/users/unit/`. Root pytest discovers `tests/users` while preserving existing `tests/auth`; users import path is `services.users.app`.

**Domain (`test_patient_entity.py`, `test_domain_contracts.py`)**

- Accept valid unsaved and persisted entities, active/inactive, linked/unlinked; reject missing/wrong normalized fields, over-255 text, invalid DNI/phone/email, future DOB, invalid status, invalid link pair, non-positive account id, naive/mismatched timestamps, active with `deactivated_at`, inactive without it.
- Verify `create_new` produces active/unlinked or active/linked entity with no timestamps; factories do not perform external checks.
- `update_personal_info`: active success updates only supplied resulting values and timestamp; inactive raises; never accepts DNI.
- `change_dni`: active and inactive success; invalid format rejected; only DNI/timestamp mutated; same DNI handled at use-case boundary.
- `deactivate` sets status/time and preserves all other fields; repeated deactivation raises.
- `reactivate` clears time; repeated reactivation raises; conflict check is orchestrated by use case.
- Link/unlink/replace methods update expected fields and timestamps; unlink on unlinked is no-op; clear-if-matches clears only matching.
- Domain layer import test: inspect or AST-check no imports from FastAPI, SQLAlchemy, Pydantic, httpx, PyJWT, or auth service.

**DTO validation (`test_patient_dtos.py`)**

- Registration normalizes whitespace and email case; rejects missing/empty/whitespace-only fields, bad DNI lengths/characters, leading zeros preserved, invalid/future DOB, invalid phone, invalid email, over-255 fields, unknown fields, non-positive `linkedAccountId`, and extra fields.
- Update normalization applies only to supplied fields; omitted fields remain unset; null/empty supplied values rejected; entirely empty body rejected; any `dni`, `status`, `linkedAccountRef`, or unknown field rejected as validation error.
- DNI-change validates trimmed 7 digits and extra fields.
- Search query trims and converts empty criteria to absent; overlong names rejected; no pagination fields.
- Patient output serialization uses camelCase names, ISO dates/UTC timestamps, `null` for absent link/deactivation, and omits internal account id.
- Appointment output validates required fields, rejects naive timestamps, serializes UTC/camelCase; order accepts only `asc`/`desc`.
- Boundary lengths exactly 255 accepted, 256 rejected; valid non-past date accepted, future date rejected; UTC current date allowed.

**Use cases with in-memory fakes**

- Fakes implement repository, account directory, appointments directory, reference generator, clock; record calls and support configurable conflicts/outages.
- Registration: creates active record with timestamps via repository, normalizes DTO inputs, no account lookup when unlinked; with link verifies one batch, assigns opaque ref, rejects missing/non-patient account (B-21/B-22), outage (B-24), duplicate pre-check and race (B-08/B-09), existing account link (B-23); ensures no save on any rejection.
- Consultation/search/list: staff by id includes inactive; patient self uses lookup by account id; missing self link rejected; missing patient rejected; search normalization/AND/ordering delegated; list include flag; no matches empty (W-06..W-11, W-18, W-25, B-29, B-30, B-33).
- Update: supplied fields merged, omitted unchanged, timestamp updated; inactive raises (B-14); missing raises (B-15); no fields/DNI caught by DTO (B-10, B-31, B-32); no save on error.
- DNI: active/inactive success, same no-op, duplicate pre-check/race mapping (W-13, B-12, B-13); no other fields changed.
- Deactivation/reactivation: transitions, invalid repeated states, missing ids, link conflict check; defensive conflict leaves inactive (W-17, W-19, B-16..B-20).
- Link/unlink: verifies before locking, missing patient first, missing/non-patient/outage results, idempotent same account/no link, replace changes ref and releases old, unlink/b replace timestamps (W-14..W-16, B-21..B-25); account already linked rejected.
- Self live check: linked active/inactive allowed; no link denied; account directory missing/non-patient denied with no data; auth outage raises 503; no repository mutation on denied request (W-20, W-25, B-30).
- Appointments: existing patient staff call even inactive; nonexistent 404 without directory call; source empty success; items sorted asc/desc with tiebreaker; source unavailable propagates 503/no empty (W-21..W-23, B-34, B-35); order invalid handled by DTO (B-36); patient own path checks link/live role before source (W-20, W-26); eligibility returns active/inactive.
- Reconciliation: all patient bindings loaded, batches respect configured size, non-patient and absent accounts marked for clear, outage aborts before any clear, conditional clear result counted, replacement race does not clear new link, no PII in result/logs (W-28). Use deterministic clock and test that `updated_at` changes only on actual clear.

**Infrastructure units**

- Settings: required vars load; missing/short/placeholder `AUTH_JWT_SECRET`, `INTERNAL_SERVICE_TOKEN`, `USERS_DB_PASSWORD` rejected; defaults for host/port/timeouts/URL/interval/batch; URL validation and unset appointments URL; secrets absent from repr.
- `JwtTokenService`: valid claims parse local role/id; expired maps token-expired; tampered, malformed, missing claims, invalid role, bad subject map invalid token; mirrors auth behavior.
- `HttpxAccountDirectory`: uses MockTransport to assert path, method, header, JSON body; maps found/missing, invalid token/non-2xx, timeout, transport error, malformed/missing-response fields to correct domain outcomes; never returns partial on malformed payload.
- `HttpxAppointmentsDirectory`: pending URL returns dependency error without network; successful empty; success list; validates all fields, timezone, patient id match; non-2xx/timeouts/invalid JSON/partial list all raise dependency error; header/path/query verification.
- Reference generator: URL-safe, nonzero length, unique across many calls, no account/data input; max length compliant.
- Patient model unit: table/column metadata, constraints/indexes, nullable fields, no delete semantics; repository mapping tested in integration.
- Worker: loop invokes use case at interval, survives failure without crashing, stops cooperatively; fake clock/session directory; no un awaited tasks.

### 7.2 API contract tests (ASGI app with dependency overrides)

Use FastAPI/httpx `TestClient` with fake repositories/ports and settings disabling worker unless specifically tested.

- Registration: 201 shape, camelCase output, no internal account id; admin/receptionist allowed; doctor/patient 403; missing auth 401; duplicate 409; DNI/field validation 422; auth outage 503; no persistence on failure (W-01..W-05, W-27, B-01..B-09, B-21..B-24, B-26, B-27).
- Consultation: staff all roles 200 active/inactive incl. linked ref; patient `/me` 200 for own active/inactive; patient cannot use `/patients/{id}` or view another; doctor can read; missing patient 404 (W-11, W-18, W-20, W-24, W-25, B-29, B-30, B-33).
- Search/list: 200 results ordering, inactive excluded from search/default list, includeInactive staff allowed, no matches `[]`, role restrictions, patient 403 (W-06..W-10, B-29).
- Update: PATCH partial 200; empty body 422; `dni` field 422 including same value; doctor/patient 403; inactive 409; missing 404; invalid field 422; no change on error (W-12, B-10, B-14, B-15, B-27, B-28, B-31, B-32).
- Admin DNI: 200 for admin active/inactive; receptionist/doctor/patient 403; duplicate 409; invalid 422; missing 404 (W-13, B-11..B-13).
- Lifecycle: deactivate by admin/receptionist, reactivate admin only; invalid repeated states 409; missing 404; conflict 409; forbidden roles 403 (W-17, W-19, B-16..B-20, B-27).
- Link endpoints: register-with-link and PUT link/replace 200; DELETE unlink 200/ref null; invalid account 422; already linked 409; auth outage 503; doctor/patient 403; missing patient 404; response never exposes `linkedAccountId` (W-02, W-14..W-16, B-21..B-25).
- Appointments: default desc and asc forward/sort; all statuses/past/future represented; valid empty list 200; source outage 503 never empty; invalid order 422 without source call; missing patient 404; patient `/me/appointments` own active/inactive; role restrictions (W-20..W-24, W-26, B-34..B-36).
- Internal eligibility: valid service token 200 active/inactive; invalid/missing token 401; user JWT does not satisfy; missing patient 404; no link/personal fields leaked.
- Global behavior: every protected route requires auth; doctor cannot mutate; patient cannot search/list/use ID routes; error envelope stable; validation details omit submitted values; unhandled exception 500 generic with no traceback/secrets; unknown internal path not accidentally matched by dynamic user route.

### 7.3 Contract tests for companion auth and internal token

- `tests/auth/unit/application/test_lookup_accounts_use_case.py`: validates batch bounds/uniqueness at input DTO, repository called once, found accounts sorted, missing omitted, no sensitive attributes in output.
- `tests/auth/unit/infrastructure/test_settings.py` extensions: required `INTERNAL_SERVICE_TOKEN`, length/placeholder validation, no repr leak.
- `tests/auth/unit/api/test_internal_accounts_api.py` (or corresponding existing API test location): 200 found/missing mix, 200 empty for no records; 401 missing/wrong service token; 422 empty/too many/duplicate/unknown fields; user JWT alone rejected; response only id/role.
- `tests/users/unit/infrastructure/test_httpx_account_directory.py`: wire-compatible request/response shape and error mapping using shared fixtures; verify timeout and malformed payloads produce 503 at API level.
- `tests/users/unit/api/test_internal_api.py`: service-token comparison success/failure, no user auth fallback, path validation.
- Extend environment contract test for `INTERNAL_SERVICE_TOKEN` as a secret placeholder; ensure `AUTH_JWT_SECRET` remains shared and documented.
- Documentation contract tests ensure users variables/contract and reconciliation procedure are present in `docs/configuracion.md`; retain valid 000 statements.

### 7.4 Integration tests (marked `integration`, require Docker/PostgreSQL)

Location: `tests/users/integration/`, using a disposable PostgreSQL container/Compose project with loopback-only ephemeral port, never the project's normal `postgres_data` volume or shared project. Run Alembic migration from root against a fresh database, then tests; clean up container/volume. Skip when Docker is unavailable.

- **Migrations (`test_migrations.py`)**: upgrade creates `patients` with identity PK, all columns/checks, unique constraints on DNI/account id/ref, ordering index, no appointment/credential/audit tables; downgrade removes table/indexes/checks; repeated upgrade/downgrade safe; `users_db` fixed in generated URL/config.
- **Repository (`test_postgres_patient_repository.py`)**:
  - `add` returns generated increasing positive ids and UTC timestamps, active/null deactivation invariants.
  - Unique DNI rejects duplicate across active and inactive (B-08/B-09), maps to domain exception; phone/email duplicates allowed (W-04).
  - Case-insensitive partial name search, exact DNI with leading zeros, AND criteria, literal `%`/`_` handling, active-only search, inactive included only list flag, ordering by lower names/id, no pagination (W-06..W-10).
  - Link unique constraint rejects same account on a second patient across statuses (B-23); unrelated unlinked patients with null link allowed.
  - `get_by_id_for_update` locks row (concurrent transaction verification); updates/save map missing patient; no delete method.
  - `revoke_link_if_matches` clears only matching current binding and refreshes timestamp; stale account id leaves replacement intact.
- **Concurrent operations (`test_patient_concurrency.py`)**:
  - Two sessions register same DNI simultaneously: exactly one commits, other receives duplicate and leaves no row.
  - Two admin DNI changes claim same existing DNI: one succeeds, other conflicts.
  - Two patients link same account concurrently: one commits, other conflicts; row remains one-to-one.
  - Concurrent modification/deactivation/link on same patient serialize; final state is one of serial orders, never partial.
  - Conditional revocation racing with replace never clears the new account.
- **Full API flow (`test_patient_flow_api.py`)**: register -> search/list -> consult -> partial update -> DNI change -> link/replace/unlink -> deactivate -> search excludes/default list excludes but direct consult/patient own read includes -> reactivate -> appointments ordering -> errors; real session/repository with fake HTTP ports or local stub. Verify timestamps/status/link preservation.
- **Reconciliation (`test_account_link_reconciliation.py`)**: real DB with linked records; fake/HTTP stub auth returns patient/nonpatient/missing/outage; successful run clears only non-patient/missing, updates timestamps, keeps personal data; outage run clears none; retry succeeds; worker/CLI against DB works; multi-run idempotent.
- **Internal contracts (`test_internal_service_contracts.py`)**: run auth companion lookup against disposable auth DB (or validate against real auth app test server) and users adapter; missing ids omitted; sensitive fields absent; service token required; verify eligibility endpoint output for active/inactive/missing and future appointment consumer expectations documented. Also test stub appointments HTTP server contract success/empty/malformed/non-2xx to ensure 503 mapping and no partial results.
- **Auth integration extensions**: auth repository `get_by_ids` real query and internal route with disposable auth database; settings env includes internal token.

### 7.5 Quality gates and definition of done

- Default `pytest` passes without Docker/PostgreSQL/external services.
- `pytest -m integration` passes when Docker is available; skip cleanly otherwise.
- Ruff lint and format checks pass on `services/users`, companion auth changes, scripts/config, and tests.
- Alembic upgrade/downgrade clean on fresh test database; no auth migration added for lookup.
- No response, log, CLI output, or error contains personal field values from validation, credentials, JWTs, password hashes, `AUTH_JWT_SECRET`, or `INTERNAL_SERVICE_TOKEN`.
- All spec scenarios are covered as grouped below:
  - **Registration/validation:** W-01..W-05, W-27; B-01..B-09, B-21..B-24.
  - **Consult/search/list:** W-06..W-11, W-18, W-24, W-25; B-29, B-30, B-33.
  - **Modification/DNI:** W-12, W-13; B-10..B-15, B-27, B-28, B-31, B-32.
  - **Lifecycle/linking:** W-14..W-17, W-19, W-20, W-28; B-16..B-25.
  - **Appointments/eligibility:** W-20..W-24, W-26; B-34..B-37.
  - **Access/security:** B-11, B-18, B-25..B-30, plus authentication/forbidden coverage at every protected route.
  - **Max length/empty results/concurrency:** W-08, W-23, W-27, and integration race tests.
  - **Internal integration failure modes:** B-24, B-34, B-37 plus adapter contract tests.
- Existing auth tests pass after settings/internal-route extensions; existing infrastructure contract tests pass after documented env/doc updates.
- Specification and documentation updated wherever implementation changes state; no code is written outside the scope of this plan and its approved spec.
