# Technical Plan: System Initialization

## Purpose and constraints

This plan defines how to implement feature `000-project-configuration` in accordance with `specs/000-project-configuration/spec.md` and the project rules in `AGENT.md`.

In this phase, only the base infrastructure is built and validated:

- one private internal network;
- one shared PostgreSQL server;
- three isolated databases (`auth_db`, `users_db`, `doctors_db`);
- one least-privilege login role and password per database;
- no host-published ports;
- tracked environment template and local-secret exclusions;
- optional startup automation with an equivalent manual path;
- Spanish primary documentation.

No FastAPI service, gateway, frontend, SQLAlchemy model, Alembic migration, API route, domain entity, application use case, or business schema is created in this phase. Future branches must add those components under the Clean Architecture layering already defined in `AGENT.md`.

## 1. Functional requirements mapped to technical modules

| Requirement | Technical implementation | Main files | Verification |
|---|---|---|---|
| FR-01. Repository template and secret exclusions | Track a placeholder environment template; ignore local `.env`, runtime output, and persisted data directories | `.env.example`, `.gitignore` | Contract tests for template placeholders and Git ignore behavior |
| FR-02. Spanish primary documentation and agent rules | Keep `AGENT.md` as the governance source; write onboarding and operations documentation in Spanish | `AGENT.md`, `README.md`, files under `docs/` | Documentation review and content checks |
| FR-03. Preflight configuration validation | Load and validate every required value before Docker Compose is called; reject empty values, placeholders, duplicate passwords, and invalid identifiers | `scripts/start.py` | Unit tests with fake command runner and temporary environment files |
| FR-04. Runtime prerequisite validation | Check that Docker and Docker Compose are available before provisioning anything | `scripts/start.py` | Unit tests simulating missing/failing Docker commands |
| FR-05. Private internal network and shared PostgreSQL server | Define one PostgreSQL service on one internal-only Compose network with a named data volume and no published ports | `docker-compose.yml` | Compose contract test and integration test |
| FR-06. Creation of three isolated databases | Run a container init script only on first volume initialization; create one database and login role per service | `infra/postgres/init/create-service-databases.sh` | Integration tests against an isolated Compose project |
| FR-07. Least-privilege credential isolation | Create roles as non-superusers without database-creation rights; revoke database `CONNECT` from `PUBLIC`; grant each role access only to its own database | `infra/postgres/init/create-service-databases.sh` | Integration tests for own-database success and cross-database denial |
| FR-08. PostgreSQL readiness within 60 seconds | Use a Compose `pg_isready` healthcheck and poll container health from the startup script with a monotonic 60-second deadline | `docker-compose.yml`, `scripts/start.py` | Unit tests with fake clocks/runners and integration test |
| FR-09. Safe abort and cleanup | On startup or readiness failure, run Compose `down` without removing volumes; preserve persisted data; return a non-zero exit code; never retry automatically | `scripts/start.py` | Unit tests for success, timeout, early exit, cleanup, and no-retry behavior |
| FR-10. Idempotent restart and data preservation | Use named volumes and idempotent role/database provisioning; normal stop/restart never deletes volumes | `docker-compose.yml`, `infra/postgres/init/create-service-databases.sh`, `scripts/start.py` | Integration restart test with a disposable probe table |
| FR-11. Manual startup equivalence | Document the same Docker Compose operations performed by the script, including validation checks, health verification, and stop/restart procedure | `docs/operacion.md` | Documentation review and manual command-path test |
| FR-12. Mandatory future activation order | Document the order database → internal services → gateway → frontend and the 60-second-per-component rule; implement only the database stage now | `README.md`, `docs/arquitectura.md`, `docs/operacion.md` | Future-phase acceptance tests when those components exist |

## 2. Folder structure and files

```text
.
├── .env.example
├── .gitignore
├── AGENT.md
├── README.md
├── docker-compose.yml
├── pyproject.toml
├── docs/
│   ├── arquitectura.md
│   ├── configuracion.md
│   └── operacion.md
├── infra/
│   └── postgres/
│       └── init/
│           └── create-service-databases.sh
├── scripts/
│   └── start.py
├── specs/
│   └── 000-project-configuration/
│       ├── spec.md
│       └── plan.md
└── tests/
    └── infrastructure/
        ├── test_documentation_contract.py
        ├── test_environment_contract.py
        ├── test_postgres_isolation.py
        └── test_startup_script.py
```

### File responsibilities

- `.env.example`: tracked template with non-secret defaults and obvious placeholder secrets. It is the only environment file that may be committed.
- `.gitignore`: excludes the real local `.env`, Python caches, test caches, local runtime output, and any local data mounts. It must not exclude `.env.example`.
- `AGENT.md`: authoritative project technology, architecture, language, security, workflow, and definition-of-done rules. This phase does not duplicate those rules in runtime modules.
- `README.md`: Spanish entry point covering scope, prerequisites, validation expectation, startup paths, mandatory future order, and links to detailed documentation.
- `docker-compose.yml`: current infrastructure topology only. In this phase it defines exactly one runtime service, `postgres`, one internal network, and one named volume.
- `pyproject.toml`: tooling configuration only for this phase, principally Ruff and pytest settings. It does not declare FastAPI, SQLAlchemy, or other future service dependencies.
- `docs/arquitectura.md`: Spanish explanation of the current base topology, future component order, shared-server logical isolation, and explicit non-goals.
- `docs/configuracion.md`: Spanish reference for every environment variable, placeholder rules, credential rules, and first-initialization password behavior.
- `docs/operacion.md`: Spanish manual operations for preflight, startup, health verification, shutdown, restart, troubleshooting, failure cleanup, and explicit destructive reset warnings.
- `infra/postgres/init/create-service-databases.sh`: POSIX shell provisioning script executed by the PostgreSQL image only when initializing an empty data volume.
- `scripts/start.py`: optional cross-platform operational launcher. It validates local configuration, checks Docker prerequisites, starts only PostgreSQL, waits for health, cleans up on failure, and returns process exit codes.
- `tests/infrastructure/`: unit, contract, and isolated integration tests for this infrastructure-only phase.

No `services/`, `gateway/`, or `frontend/` directory is created by this plan. Those trees belong to their respective later branches and must then follow the layer rules in `AGENT.md`.

## 3. Data model and schemas

### Application schemas

No application table, schema, migration, seed, or ORM model is created in this phase.

Alembic and SQLAlchemy are therefore intentionally absent from `000-project-configuration`. Each future service will own the schema and migrations for its own database in its own branch.

### Physical database catalog

The single PostgreSQL server contains four databases:

| Database | Owner / login role | Purpose |
|---|---|---|
| `postgres` | PostgreSQL administrator defined by `POSTGRES_USER` | Maintenance and provisioning only; never used by application services |
| `auth_db` | `auth_service` | Future authentication-service data |
| `users_db` | `users_service` | Future users-service data |
| `doctors_db` | `doctors_service` | Future doctors-service data |

The database names are fixed by project convention. Usernames are supplied through environment variables with the defaults above. Passwords are always supplied through the local environment file.

### Role model

Each service role must be created with these attributes:

- `LOGIN`
- `NOSUPERUSER`
- `NOCREATEDB`
- `NOCREATEROLE`
- `NOREPLICATION`
- `NOBYPASSRLS`

The administrator role is used only by the PostgreSQL image bootstrap and the provisioning script. It must never be copied into future service configuration.

### Grants and isolation rules

For each service database:

1. The service role is the database owner.
2. `CONNECT` on the database is revoked from `PUBLIC`.
3. The owning service role receives `CONNECT` for its own database.
4. No grant is created that allows a service role to connect to another service database.
5. No cross-database extension, foreign data wrapper, linked database, or shared schema is created.

For the maintenance database `postgres`:

1. `CONNECT` is revoked from `PUBLIC`.
2. Only the administrator retains maintenance access.
3. Service roles receive no application access to the maintenance database.

These grants provide logical isolation on a shared server. They do not provide separate-cluster isolation; that stronger alternative was explicitly rejected by the specification.

### Persistence model

- PostgreSQL data is stored in the named Compose volume `postgres_data`.
- Containers and networks may be removed during failure cleanup, but the named volume must not be removed by the startup script.
- Removing the volume is a destructive operator action and must be documented separately from normal shutdown.

### Initialization lifecycle

The provisioning script runs only on first initialization of an empty PostgreSQL data volume.

On later restarts:

- existing databases and roles are reused;
- passwords are not silently changed by the startup script;
- changing an existing password requires an explicit administrator procedure documented in `docs/configuracion.md`;
- recreating a clean catalog requires explicitly removing the test or development volume, with a clear data-loss warning.

## 4. Interfaces, contracts, and signatures

### 4.1 Environment-variable contract

All variables are read from the repository-root local environment file. The tracked template is `.env.example`; the real file is `.env` and is ignored by Git.

| Variable | Required | Secret | Template value / rule |
|---|---:|---:|---|
| `POSTGRES_USER` | Yes | No | `medical_admin` by default; must differ from every service username |
| `POSTGRES_PASSWORD` | Yes | Yes | Placeholder such as `change_me_postgres_admin_password`; must be replaced locally |
| `POSTGRES_DB` | Yes | No | `postgres` by default; maintenance database only |
| `AUTH_DB_USER` | Yes | No | `auth_service` by default |
| `AUTH_DB_PASSWORD` | Yes | Yes | Placeholder such as `change_me_auth_db_password`; must be replaced locally |
| `USERS_DB_USER` | Yes | No | `users_service` by default |
| `USERS_DB_PASSWORD` | Yes | Yes | Placeholder such as `change_me_users_db_password`; must be replaced locally |
| `DOCTORS_DB_USER` | Yes | No | `doctors_service` by default |
| `DOCTORS_DB_PASSWORD` | Yes | Yes | Placeholder such as `change_me_doctors_db_password`; must be replaced locally |

Validation rules:

- Every variable above must be present and non-empty.
- A secret is invalid if it is empty or still matches the template placeholder pattern, including values beginning with `change_me`.
- All four passwords must be pairwise distinct.
- All four usernames must be pairwise distinct.
- Database and role identifiers must match `^[a-z_][a-z0-9_]*$` and must not exceed 63 characters.
- Validation errors may name the invalid variable but must never include its value when the variable is secret.
- The startup script must not generate or substitute missing secret values.

Database names are not environment-configurable in this phase. They are fixed as `auth_db`, `users_db`, and `doctors_db` to match `AGENT.md` and to prevent accidental catalog drift during initial provisioning.

### 4.2 Docker Compose contract

`docker-compose.yml` defines only the current base topology.

| Element | Contract |
|---|---|
| Compose project name | `medical-center` |
| Runtime service | `postgres` only |
| Image | Pinned PostgreSQL major-version Alpine image, `postgres:17-alpine` |
| Internal DNS name | `postgres` |
| Internal port | `5432` |
| Host-published ports | None |
| Environment source | Repository-root `.env`, passed through Compose interpolation |
| Initialization mount | `./infra/postgres/init` mounted read-only to `/docker-entrypoint-initdb.d` |
| Data volume | Named volume `postgres_data` mounted at `/var/lib/postgresql/data` |
| Network | `medical-center-internal`, `internal: true` |
| Healthcheck | `pg_isready` against the maintenance database |
| Healthcheck timing | 2-second interval, 2-second timeout, 25 retries, 5-second start period |
| Restart policy | No automatic application restart policy is required for this local baseline |

The Compose contract prohibits `ports`, `expose` host mappings intended for publication, host bind mounts for database data, privileged mode, and additional runtime services in this phase.

### 4.3 Startup-script interface

The optional launcher is invoked from the repository root:

```text
python scripts/start.py [--env-file PATH]
```

Default environment file: repository-root `.env`.

Exit codes:

| Exit code | Meaning |
|---:|---|
| `0` | PostgreSQL became healthy within 60 seconds |
| `2` | Configuration or prerequisite preflight failed; nothing was started |
| `3` | Compose startup or PostgreSQL readiness failed; cleanup was attempted |
| `1` | Unexpected launcher failure |

No automatic retry is performed for any failure.

Python interface signatures for the launcher module:

```text
class CommandResult:
    return_code: int
    stdout: str
    stderr: str

class CommandRunner(Protocol):
    def run(command: Sequence[str], *, cwd: Path | None = None) -> CommandResult

class BootstrapError(RuntimeError):
    exit_code: int

class ConfigurationError(BootstrapError):
    exit_code = 2

class ReadinessError(BootstrapError):
    exit_code = 3

@dataclass(frozen=True)
class BootstrapConfig:
    env_file: Path
    postgres_user: str
    postgres_password: str          # repr disabled
    postgres_db: str
    auth_db_user: str
    auth_db_password: str           # repr disabled
    users_db_user: str
    users_db_password: str          # repr disabled
    doctors_db_user: str
    doctors_db_password: str        # repr disabled

def load_config(env_file: Path) -> BootstrapConfig
def validate_config(values: Mapping[str, str], env_file: Path) -> BootstrapConfig
def ensure_prerequisites(config: BootstrapConfig, runner: CommandRunner) -> None
def compose_up_postgres(config: BootstrapConfig, runner: CommandRunner) -> None
def wait_for_postgres_healthy(
    config: BootstrapConfig,
    runner: CommandRunner,
    timeout_seconds: float = 60,
    poll_interval_seconds: float = 1,
) -> None
def cleanup_failed_attempt(config: BootstrapConfig, runner: CommandRunner) -> None
def start_base_environment(
    config: BootstrapConfig,
    runner: CommandRunner,
) -> int
def main(argv: Sequence[str] | None = None) -> int
```

Implementation constraints for the launcher:

- Identifiers are English; comments and docstrings are Spanish, per `AGENT.md`.
- Only Python standard-library modules are required so that the bootstrap can run from a clean checkout before any virtual-environment or service dependency setup.
- Secret-bearing fields must use `repr=False`, and error messages must never interpolate secret values.
- The repository root is resolved from the script location, not assumed to be the caller's current directory.
- Compose commands are executed with an explicit `--env-file` and `--project-directory` so that manual and scripted paths use the same files.
- Time is measured with a monotonic clock and polling uses injectable clock/sleep functions in tests.

### 4.4 PostgreSQL provisioning interface

`create-service-databases.sh` is executed inside the PostgreSQL container during first initialization.

Inputs are environment variables only:

- administrator: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`;
- fixed databases: `auth_db`, `users_db`, `doctors_db`;
- service logins/passwords: `AUTH_DB_USER`, `AUTH_DB_PASSWORD`, `USERS_DB_USER`, `USERS_DB_PASSWORD`, `DOCTORS_DB_USER`, `DOCTORS_DB_PASSWORD`.

Outputs are catalog objects only: roles, databases, ownership, and connection grants. The script must not print passwords and must stop on the first PostgreSQL error.

### 4.5 Future service connection contract

When later branches implement the internal services, each service connects only to its own database through the private network:

| Future service | Host | Port | Database | Login |
|---|---|---:|---|---|
| Authentication | `postgres` | `5432` | `auth_db` | Value of `AUTH_DB_USER` |
| Users | `postgres` | `5432` | `users_db` | Value of `USERS_DB_USER` |
| Doctors | `postgres` | `5432` | `doctors_db` | Value of `DOCTORS_DB_USER` |

No future service receives `POSTGRES_USER` or `POSTGRES_PASSWORD`. No HTTP API is defined by this phase.

## 5. Main algorithms and pseudocode

### 5.1 Configuration loading and validation

```text
load_config(env_file):
    if env_file does not exist:
        fail ConfigurationError("local environment file is missing")

    values = {}
    for each non-empty, non-comment line:
        parse KEY=VALUE without shell expansion
        if KEY already exists:
            fail ConfigurationError("duplicate variable: KEY")
        values[KEY] = VALUE

    return validate_config(values, env_file)

validate_config(values, env_file):
    for each required variable:
        if missing or empty:
            fail ConfigurationError("required variable is missing: NAME")

    for each secret variable:
        if value is a template placeholder:
            fail ConfigurationError("placeholder secret must be replaced: NAME")

    if passwords are not pairwise distinct:
        fail ConfigurationError("database passwords must be distinct")

    if usernames are not pairwise distinct or invalid identifiers:
        fail ConfigurationError("database usernames must be distinct valid identifiers")

    return immutable BootstrapConfig(...)
```

### 5.2 Optional startup orchestration

```text
start_base_environment(config, runner):
    ensure_prerequisites(config, runner)

    compose_started = false
    try:
        compose_up_postgres(config, runner)
        compose_started = true

        wait_for_postgres_healthy(
            config,
            runner,
            timeout_seconds = 60,
            poll_interval_seconds = 1,
        )
        return 0

    except BootstrapError:
        if compose_started:
            cleanup_failed_attempt(config, runner)
        return error.exit_code

    except unexpected error:
        if compose_started:
            cleanup_failed_attempt(config, runner)
        return 1
```

`ensure_prerequisites` checks, in order:

1. Docker executable exists.
2. Docker daemon responds to a version query.
3. Docker Compose v2 is available.

`compose_up_postgres` runs Compose for the `postgres` service only, in detached mode. It does not start future services, the gateway, or the frontend.

`wait_for_postgres_healthy` polls the Compose service health state using a monotonic deadline. It succeeds immediately when PostgreSQL reports healthy. It fails if the 60-second deadline is reached or if the container exits before becoming healthy.

`cleanup_failed_attempt` runs Compose `down` without volume removal. It removes containers and the Compose-managed network created for the attempt while preserving `postgres_data`. A cleanup failure is reported without secrets and does not mask the original failure category.

### 5.3 PostgreSQL first-initialization provisioning

```text
for each (database_name, login_role, login_password):
    if login_role does not exist:
        create login role with non-superuser, non-createdb attributes
    set login_role password from environment

    if database_name does not exist:
        create database owned by login_role
    ensure database owner is login_role

    revoke CONNECT on database from PUBLIC
    grant CONNECT on database to login_role

revoke CONNECT on maintenance database from PUBLIC
ensure no service role can connect to another service database
```

Identifiers used in dynamic DDL come only from the fixed database-name constants and validated role identifiers above. Passwords are passed as quoted PostgreSQL literals through `psql` variables and are never echoed.

### 5.4 Manual startup equivalence

The documented manual path performs the same operations without the Python launcher:

```text
confirm .env exists and contains no placeholders
confirm Docker and Docker Compose are available
run Compose up for postgres only
poll or inspect PostgreSQL health for at most 60 seconds
on failure, stop the attempted Compose project without removing volumes
on success, leave only PostgreSQL running
```

The manual path must not publish a host port and must not create the future application components.

### 5.5 Future activation contract

This phase implements only sequence position 1. Later branches must extend the same sequencing contract:

```text
start and wait for database health (max 60 s)
start authentication, users, and doctors services (max 60 s each)
start gateway (max 60 s)
start frontend (max 60 s)
```

A failed or timed-out component aborts that attempt, cleans up resources started by the attempt, preserves persisted data, prevents later groups from starting, and returns an error.

## 6. Key technical decisions and discarded alternatives

| Decision | Chosen approach | Discarded alternative | Rationale |
|---|---|---|---|
| Database topology | One shared PostgreSQL server with separate databases and roles | One PostgreSQL container per service | Matches the specification and `AGENT.md`; reduces local resource use while preserving logical credential isolation |
| Database names | Fixed `auth_db`, `users_db`, and `doctors_db` | Fully configurable database names | Prevents catalog drift and matches the declared project convention |
| Credential provisioning | Container init shell script using `psql` | SQL-only init file or future application bootstrap | Shell plus `psql` variables safely parameterizes role/database creation and passwords; no application code exists to bootstrap the catalog |
| Network exposure | Internal-only Compose network with no published ports | Publishing PostgreSQL on a host or localhost port | The specification requires host unreachability in this phase; administration is performed with `docker compose exec` |
| Data persistence | Named Compose volume | Host bind mount | Named volumes are portable across developer machines and avoid Windows/macOS path and permission problems |
| Failure cleanup | `docker compose down` without `--volumes` | `docker compose down --volumes` during startup failures | Removes attempt resources while preserving persisted development data |
| Startup launcher | Single Python standard-library script under `scripts/` | Separate PowerShell and Bash launchers, Make, or a service application for bootstrap | One cross-platform, testable implementation without requiring a virtual environment or service dependencies before Docker starts |
| Configuration parsing in the launcher | Small typed standard-library parser | `pydantic-settings` in the bootstrap script | The launcher is operational tooling, not a FastAPI/Pydantic service DTO; standard-library parsing keeps clean-checkout bootstrap simple. Future services still use `pydantic-settings` per `AGENT.md` |
| Readiness detection | Compose `pg_isready` healthcheck plus script polling | Host TCP connection or an application HTTP health endpoint | PostgreSQL cannot be reached from the host by design, and no application exists in this phase |
| Image versioning | Pinned PostgreSQL major version | `postgres:latest` | Major-version pinning improves reproducibility; upgrades become deliberate changes |
| Integration-test database access | `docker compose exec ... psql` inside the isolated test project | Adding a Python PostgreSQL driver solely for this phase | Avoids introducing a production driver dependency before the first service branch; the same `psql` path verifies real grants |
| Compose organization | One current `docker-compose.yml` containing only PostgreSQL | Separate override files or service profiles now | Keeps the 000 phase minimal; later branches extend one topology when their components exist |

## 7. Test strategy

### 7.1 Unit tests

File: `tests/infrastructure/test_startup_script.py`

Use a fake `CommandRunner`, temporary environment files, and injected clock/sleep functions. Docker must not be required.

Cover:

- complete valid configuration loads successfully;
- missing `.env` fails before any command runs;
- every missing required variable fails with its variable name and no secret value;
- each placeholder secret is rejected;
- duplicate passwords are rejected;
- duplicate or invalid usernames are rejected;
- missing Docker executable fails preflight;
- failing Docker daemon/version queries fail preflight;
- missing Docker Compose fails preflight;
- successful path calls Compose up for `postgres` only and waits for health;
- healthy result returns exit code `0`;
- readiness timeout returns exit code `3`, calls cleanup, and performs no retry;
- container early exit triggers the same abort path;
- cleanup uses Compose `down` without volume removal;
- preflight failures never call Compose up or cleanup;
- no secret canary value appears in exceptions, captured output, or logs;
- manual-equivalence command construction uses the same project, environment file, service, and no published port.

### 7.2 Contract tests

Files:

- `tests/infrastructure/test_environment_contract.py`
- `tests/infrastructure/test_documentation_contract.py`

Cover:

- `.env.example` contains every required variable;
- every secret in `.env.example` is an obvious placeholder;
- non-secret defaults match the agreed usernames and maintenance database;
- `.gitignore` ignores `.env` but not `.env.example`;
- `git check-ignore` confirms local environment files are ignored when Git is available;
- `README.md` and operational documentation are present and written in Spanish;
- documentation states the current-phase scope, mandatory future order, 60-second limit, abort/cleanup behavior, and data-preservation rule;
- documentation states that services, gateway, and frontend belong to later branches.

### 7.3 Compose contract checks

When Docker Compose is available, render the Compose model with an isolated test environment file and assert:

- exactly one service exists: `postgres`;
- the service has no `ports` entries;
- the service is attached to `medical-center-internal`;
- the network is internal;
- the named volume `postgres_data` is mounted at the PostgreSQL data directory;
- the init directory is mounted read-only;
- the healthcheck uses `pg_isready`;
- no gateway, frontend, or application service is defined in this phase.

These checks may run as integration-marked tests because they require the Docker CLI.

### 7.4 Integration tests

File: `tests/infrastructure/test_postgres_isolation.py`

Mark integration tests with `pytest.mark.integration`. Run them only against a dedicated Compose project name and temporary test environment file. Cleanup of the test project may remove its test-only volume; it must never target the normal `medical-center` project volume.

Cover:

1. PostgreSQL becomes healthy within 60 seconds.
2. `auth_db`, `users_db`, and `doctors_db` exist.
3. Each service role can connect to its own database.
4. Each service role is denied connection to the other two databases.
5. Service roles are not superusers and cannot create databases.
6. Service roles cannot connect to the maintenance database.
7. The administrator can perform maintenance provisioning.
8. `docker compose port postgres 5432` publishes no host endpoint.
9. A disposable probe table created by a test in one test database survives a service restart and is explicitly dropped by the test afterward.
10. Re-running project startup does not duplicate databases or roles.

Cross-database checks execute `psql` inside the PostgreSQL container network namespace using each service credential. They assert a non-zero `psql` result and a permission/authentication failure message without printing passwords.

### 7.5 Quality gates and definition of done

For this infrastructure-only phase, completion requires:

- `pytest -m "not integration"` passes on a machine without a running project;
- integration tests pass when Docker is available and explicitly enabled;
- Ruff check and format verification pass for `scripts/start.py` and infrastructure tests;
- `.env.example` contains placeholders only;
- `.env` and local runtime data are ignored by Git;
- rendered Compose configuration contains no host-published PostgreSQL port;
- documentation is in Spanish for primary project content;
- no service, gateway, frontend, API, ORM model, migration, or business schema was introduced;
- `spec.md` and this plan remain consistent with the implemented files.
