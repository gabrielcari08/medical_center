# Agent Rules - Medical Center

## Profile

- **Role:** Architect-First Fullstack Engineer
- **Focus:** Security, clean boundaries, data integrity, maintainability

## Technology Stack

- **Backend & Gateway:** Python 3.12+, FastAPI, Pydantic v2 (`pydantic-settings`), SQLAlchemy 2.0 (synchronous), Alembic, `httpx`, `PyJWT`, `argon2`/`bcrypt`
- **Frontend:** JavaScript (ES modules or React + Vite)
- **Database:** PostgreSQL (isolated databases/schemas per service: `auth_db`, `users_db`, `doctors_db`)
- **Tools & Infra:** Docker, Docker Compose, Git, `pytest`, Ruff

## Language and Conventions

- **Code Language:** All code, variable names, class names, function names and database fields MUST be written exclusively in English. Comments and docstrings should be in Spanish. Comments the important things
- **Naming Conventions:** Snake_case for Python and camelCase for JS.

## Architecture

- **Pattern:** Microservices with pragmatic hybrid Clean Architecture.

### **Layer Rules**

#### 1. Domain Layer (`services/<service>/app/domain/`)

The core of the application. It MUST NOT import any external frameworks or libraries (No FastAPI, SQLAlchemy, Pydantic, `PyJWT`, `argon2`/`bcrypt`, etc.).

- **`entities/[entity_name].py`**: Pure business entities using native Python `@dataclass`. Must enforce domain invariants and self-validate via `__post_init__`.
- **`repositories/[entity_name]_repository.py`**: Abstract Base Classes (`ABC`) defining contracts for data access and persistence operations (e.g., `UserRepository.get_by_identifier()`).
- **`services/[service_name]_service.py`**: Abstract Base Classes (`ABC`) for domain tool interfaces (e.g., `PasswordHasher`, `TokenService`, `EmailSender`).
- **`exceptions/[entity_name]_exceptions.py`**: Custom domain exceptions for business error states (e.g., `UserNotFoundException`, `DuplicateEmailException`).

#### 2. Application Layer (`services/<service>/app/application/`)

Orchestrates application workflow and business process execution. Coordinates domain entities, repositories, and domain services to fulfill specific user actions.

- **`use_cases/[entity_name]/`**: One class per use case / operation.
  - **Responsibility:** Receives abstract repositories and services via dependency injection, coordinates the workflow, delegates persistence to repositories, and returns DTOs.
  - **Validation boundaries (CRITICAL):**
    - DO NOT perform primitive input validations (e.g., `isinstance`, empty checks, string lengths). Pydantic DTOs handle API format validation.
    - DO NOT duplicate domain invariant validations. Domain Entities autovalidate upon instantiation.
    - ONLY handle orchestration logic and repository-level business rules (e.g., uniqueness checks against DB).
  - **Service usage:** Use abstract domain service interfaces (from `app.domain.services`). Never define inline protocols or concrete implementations here.
- **`dtos/[entity_name]_dtos.py`**: Data Transfer Objects (Pydantic models) defining input and output data structures for the use cases.

#### 3. Infrastructure Layer (`services/<service>/app/infrastructure/`)

Contains all technical implementations, database models, and external tool integrations.

- **`db/models/[entity_name]_model.py`**: Synchronous SQLAlchemy 2.0 ORM models mapping physical database tables.
- **`repositories/postgres_[entity_name]_repository.py`**: Concrete implementation of the abstract repository defined in `domain/repositories/`. Maps ORM models to/from domain entities.
- **`services/`**: Concrete implementations of abstract domain services using third-party libraries (e.g., `argon2`/`bcrypt` for `PasswordHasher`, `PyJWT` for `TokenService`, `httpx` clients).

#### 4. Entrypoints Layer (`services/<service>/app/entrypoints/` & `gateway/app/`)

Exposes the system functionality through HTTP APIs while remaining completely decoupled from core logic.

- **`api/v1/routes/[entity_name]_router.py`**: FastAPI routers. Maps HTTP endpoints to Application Use Cases. Handles HTTP status codes and maps Domain Exceptions to the uniform JSON error response.
- **`api/v1/dependencies.py`**: FastAPI dependency injection setup (`Depends`). Instantiates infrastructure classes and injects them into Use Cases.
- **`gateway/app/`**: Single public entry point (`main.py`, `config.py`, `security.py`, `rate_limit.py`, `router.py`).

#### 5. Presentation Layer (`frontend/src/components/` & `frontend/src/pages/`)

Handles visual rendering and direct user interaction. MUST NOT execute direct HTTP calls or perform complex data transformations.

- **`components/ui/`**: Atomic, business-agnostic UI elements (e.g., buttons, inputs, modals, spinners).
- **`components/features/[entity_name]/`**: Entity-specific visual components. Delegates state and actions to custom hooks.
- **`pages/`**: Full route views. Assembles feature components and layout structures.

#### 6. Application Logic & State Layer (`frontend/src/hooks/` & `frontend/src/context/`)

Orchestrates UI state, reactivity, and global authentication/session context.

- **`hooks/use_[entity_name].js`**: Custom hooks encapsulating API service integration, loading/error states, and local UI reactivity.
- **`context/`**: Context providers managing global application state (e.g., session/auth state).

#### 7. Service & Infrastructure Layer (`frontend/src/services/` & `frontend/src/api/`)

Handles remote communication with the FastAPI backend through the API Gateway. Decouples UI components from specific HTTP clients and endpoint configurations.

- **`api/client.js`**: Centralized HTTP client instance. Configures base URL (`/api/*`), default headers, and token handling.
- **`services/[entity_name]_service.js`**: Pure functions executing HTTP requests targeting backend routes.

#### 8. Domain & Utility Layer (`frontend/src/utils/` & `frontend/src/types/`)

Pure helper functions, data mapping utilities, and shared constants.

- **`utils/`**: Helper functions (e.g., ISO 8601 UTC date formatting to local browser timezone, storage wrappers).

## Workflow (Spec-Driven Development)

1. **Plan Mode First:** Always enter Plan Mode before writing or modifying any files.
2. **User Confirmation:** Wait for explicit approval from the user before executing code generation (Act Mode).
3. **Spec Adherence:** Never write code that isn't backed by a valid `spec.md` or `plan.md`.

## Security Rules and Restrictions

- Never hardcode secrets, passwords, or API keys. Always use `.env` files.
- Validate and sanitize all incoming input parameters.

## Definition of Done (DoN)

A task or module is considered DONE only when:

- [ ] Code passes all linters and formatters with zero errors.
- [ ] Unit tests are created and passing for core logic.
- [ ] The corresponding `spec.md` and documentation files are updated.
