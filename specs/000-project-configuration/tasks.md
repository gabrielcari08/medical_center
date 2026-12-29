# Tasks: System Initialization

## Execution rules

- Implement tasks in the numbered order; a task must not start until its dependencies are complete.
- Each task is sized for approximately 20-30 minutes.
- This phase creates only the base infrastructure: internal network, PostgreSQL, isolated databases, configuration template, startup automation, tests, and Spanish documentation.
- Do not create services, gateway, frontend, APIs, ORM models, migrations, or business schemas in this phase.
- Functional requirement identifiers (`FR-*`) refer to the mapping in `specs/000-project-configuration/plan.md`.

## T01 — Add Git exclusions for local secrets and runtime data

- **Estimate:** 20 minutes
- **Functional requirements covered:** FR-01
- **Files to create/modify:** `.gitignore`
- **Depends on:** None

- [x] Ignore the local `.env` file and local environment variants.
- [x] Ignore Python caches, pytest cache, and local runtime output.
- [x] Keep `.env.example` trackable.

**Done when:** `git check-ignore -v .env` reports a matching ignore rule, while `git check-ignore -v .env.example` reports no match.

## T02 — Add the tracked environment template

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-03
- **Files to create/modify:** `.env.example`
- **Depends on:** T01

- [x] Add `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`.
- [x] Add user and password variables for authentication, users, and doctors.
- [x] Use obvious `change_me_...` placeholders for every secret.
- [x] Keep database names out of the template; they remain fixed by project convention.

**Done when:** Searching `.env.example` finds all nine required variables and every secret assignment starts with `change_me_`.

## T03 — Add root tooling configuration

- **Estimate:** 20 minutes
- **Functional requirements covered:** Supports verification of FR-03, FR-04, FR-08, and FR-09
- **Files to create/modify:** `pyproject.toml`
- **Depends on:** None

- [x] Configure Ruff for Python tooling files created in this phase.
- [x] Configure pytest for `tests/infrastructure`.
- [x] Register the `integration` marker.
- [x] Keep the file tooling-only; do not add FastAPI, SQLAlchemy, or frontend dependencies.

**Done when:** `python -c "import tomllib; tomllib.load(open('pyproject.toml', 'rb'))"` exits with code `0`, and `pytest --markers` lists `integration`.

## T04 — Add environment and Git contract tests

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01, FR-03
- **Files to create/modify:** `tests/infrastructure/test_environment_contract.py`
- **Depends on:** T01, T02, T03

- [x] Assert that `.env.example` contains every required variable.
- [x] Assert that every template secret is a placeholder.
- [x] Assert the agreed non-secret defaults for usernames and maintenance database.
- [x] Assert that `.env` is ignored and `.env.example` is not ignored.
- [x] Run the tests without Docker.

**Done when:** `pytest tests/infrastructure/test_environment_contract.py -q` passes.

## T05 — Define the PostgreSQL Compose topology

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-05, FR-08
- **Files to create/modify:** `docker-compose.yml`, `infra/postgres/init/.gitkeep`
- **Depends on:** T04

- [x] Set the Compose project name to `medical-center`.
- [x] Define only the `postgres` service, using the pinned `postgres:17-alpine` image.
- [x] Interpolate administrator and service credentials from the local environment file.
- [x] Mount `postgres_data` at the PostgreSQL data directory.
- [x] Mount `./infra/postgres/init` read-only at `/docker-entrypoint-initdb.d`.
- [x] Attach PostgreSQL to `medical-center-internal` with `internal: true`.
- [x] Add the `pg_isready` healthcheck with a 2-second interval, 2-second timeout, 25 retries, and 5-second start period.
- [x] Publish no host ports and define no gateway, frontend, or application service.

**Done when:** `docker compose --env-file .env.example config` exits with code `0`, and the rendered configuration shows only `postgres`, no `ports` entries, the internal network, the named volume, and the healthcheck.

## T06 — Add Compose contract tests

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-05, FR-08
- **Files to create/modify:** `tests/infrastructure/test_postgres_isolation.py`
- **Depends on:** T03, T05

- [x] Render the Compose model using an isolated test environment file.
- [x] Assert that exactly one service exists and it is `postgres`.
- [x] Assert that no host ports are published.
- [x] Assert the internal network, named volume, read-only init mount, pinned image, and healthcheck.

**Done when:** `pytest -m integration tests/infrastructure/test_postgres_isolation.py -q -k compose` passes when Docker is available.

## T07 — Add the isolated integration-test harness

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-05, FR-08
- **Files to create/modify:** `tests/infrastructure/test_postgres_isolation.py`
- **Depends on:** T06

- [x] Use a dedicated Compose project name separate from `medical-center`.
- [x] Generate a temporary test environment file with distinct non-placeholder passwords.
- [x] Add start, stop, health-wait, and `psql` helper functions that never print passwords.
- [x] Ensure teardown removes only the isolated test project.
- [x] Add a smoke test proving PostgreSQL can start and become healthy.

**Done when:** `pytest -m integration tests/infrastructure/test_postgres_isolation.py -q -k healthy` passes, and teardown removes only the test project.

## T08 — Provision service roles and databases

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-06, FR-10
- **Files to create/modify:** `infra/postgres/init/create-service-databases.sh`, `tests/infrastructure/test_postgres_isolation.py`
- **Depends on:** T02, T05, T07

- [x] Remove the temporary `.gitkeep` marker once the real script exists.
- [x] Use a POSIX shell script with strict error handling.
- [x] Create `auth_service`, `users_service`, and `doctors_service` only if missing.
- [x] Apply `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, and `NOBYPASSRLS`.
- [x] Set each role password from its environment variable without echoing it.
- [x] Create `auth_db`, `users_db`, and `doctors_db` only if missing, owned by their respective roles.
- [x] Add integration assertions for database and role existence.

**Done when:** `pytest -m integration tests/infrastructure/test_postgres_isolation.py -q -k databases_and_roles` passes.

## T09 — Enforce least-privilege database isolation grants

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-07, FR-10
- **Files to create/modify:** `infra/postgres/init/create-service-databases.sh`, `tests/infrastructure/test_postgres_isolation.py`
- **Depends on:** T08

- [x] Revoke `CONNECT` from `PUBLIC` on every service database.
- [x] Revoke `CONNECT` from `PUBLIC` on the maintenance database.
- [x] Grant `CONNECT` only to each database-owning service role.
- [x] Grant no service role access to another service database or to the maintenance database.
- [x] Create no cross-database extensions, foreign data wrappers, linked databases, or shared schemas.
- [x] Add integration assertions for permitted and denied connections.

**Done when:** `pytest -m integration tests/infrastructure/test_postgres_isolation.py -q -k isolation` passes: each role connects only to its own database, cross-database and maintenance-database access are denied, and service roles are neither superusers nor database creators.

## T10 — Implement startup configuration loading and validation

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-03
- **Files to create/modify:** `scripts/start.py`, `tests/infrastructure/test_startup_script.py`
- **Depends on:** T02, T03

- [x] Define `BootstrapConfig` with secret fields excluded from `repr`.
- [x] Parse the environment file without shell expansion.
- [x] Reject missing files, malformed lines, and duplicate keys.
- [x] Reject missing or empty required values.
- [x] Reject placeholder secrets.
- [x] Reject duplicate passwords, duplicate usernames, and invalid identifiers.
- [x] Keep identifiers in English and write comments/docstrings in Spanish.
- [x] Add unit tests for valid loading and every validation failure category.

**Done when:** `pytest tests/infrastructure/test_startup_script.py -q -k config` passes without Docker, and failure messages contain variable names but no secret canary values.

## T11 — Implement Docker prerequisite checks

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-04
- **Files to create/modify:** `scripts/start.py`, `tests/infrastructure/test_startup_script.py`
- **Depends on:** T10

- [x] Define `CommandResult` and a `CommandRunner` protocol.
- [x] Add a standard-library subprocess-based runner for real execution.
- [x] Check that the Docker executable exists.
- [x] Check that the Docker daemon responds.
- [x] Check that Docker Compose v2 is available.
- [x] Return preflight failures with exit code `2` before any Compose mutation command.

**Done when:** `pytest tests/infrastructure/test_startup_script.py -q -k prerequisite` passes, including assertions that preflight failures never call Compose up or down.

## T12 — Implement PostgreSQL startup and health polling

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-05, FR-08
- **Files to create/modify:** `scripts/start.py`, `tests/infrastructure/test_startup_script.py`
- **Depends on:** T05, T11

- [x] Build Compose commands with explicit `--env-file` and `--project-directory`.
- [x] Start only the `postgres` service in detached mode.
- [x] Poll PostgreSQL health with a monotonic 60-second deadline and 1-second interval.
- [x] Fail promptly if the container exits before becoming healthy.
- [x] Use injectable clock and sleep functions for deterministic tests.
- [x] Add unit tests for command construction, healthy polling, timeout, and early exit.

**Done when:** `pytest tests/infrastructure/test_startup_script.py -q -k "compose_up or health"` passes without Docker.

## T13 — Implement safe abort, cleanup, and exit codes

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-09, FR-10
- **Files to create/modify:** `scripts/start.py`, `tests/infrastructure/test_startup_script.py`
- **Depends on:** T12

- [x] Track whether the current attempt started Compose resources.
- [x] On startup or readiness failure, run Compose `down` without `--volumes`.
- [x] Preserve the `postgres_data` volume during failure cleanup.
- [x] Use exit code `2` for preflight failures, `3` for startup/readiness failures, and `1` for unexpected failures.
- [x] Ensure cleanup failure does not mask the original failure category.
- [x] Perform no automatic retry.
- [x] Add unit tests for timeout cleanup, early-exit cleanup, exit codes, and single-attempt behavior.

**Done when:** `pytest tests/infrastructure/test_startup_script.py -q -k "cleanup or timeout or early_exit"` passes, and the fake runner shows `down` without `--volumes` after exactly one Compose up attempt.

## T14 — Wire the startup CLI

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-03, FR-04, FR-08, FR-09
- **Files to create/modify:** `scripts/start.py`
- **Depends on:** T10, T11, T12, T13

- [x] Add argument parsing for optional `--env-file`.
- [x] Resolve the repository root from the script location.
- [x] Sequence validation, prerequisites, Compose up, health polling, success, and cleanup.
- [x] Print concise stage messages without secret values.
- [x] Return documented process exit codes from `main`.

**Done when:** `python scripts/start.py --help` exits with code `0`, and `python scripts/start.py --env-file does-not-exist.env` exits with code `2` without starting Docker resources.

## T15 — Complete startup orchestration unit coverage

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-03, FR-04, FR-08, FR-09, FR-11
- **Files to create/modify:** `tests/infrastructure/test_startup_script.py`
- **Depends on:** T14

- [x] Cover the complete successful path from configuration to healthy PostgreSQL.
- [x] Cover every preflight failure path and assert that nothing is started.
- [x] Cover readiness timeout and container early exit.
- [x] Cover cleanup, exit codes, and no-retry behavior.
- [x] Cover equivalence between script-built Compose commands and the documented manual commands.
- [x] Assert that secret canary values never appear in output or exceptions.

**Done when:** `pytest tests/infrastructure/test_startup_script.py -q` passes without Docker.

## T16 — Document configuration in Spanish

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-01, FR-03, FR-07
- **Files to create/modify:** `docs/configuracion.md`
- **Depends on:** T02, T10

- [x] Document every required environment variable in Spanish.
- [x] Explain placeholders, distinct passwords, distinct usernames, and identifier rules.
- [x] Explain first-initialization provisioning and why later password changes are not automatic.
- [x] Document the explicit administrator password-rotation procedure.
- [x] Warn that volume removal is destructive and separate from normal shutdown.

**Done when:** Searching `docs/configuracion.md` finds all nine variables, the placeholder rule, the password-rotation procedure, and the destructive volume warning.

## T17 — Document scope, architecture, and future activation order

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-02, FR-12
- **Files to create/modify:** `README.md`, `docs/arquitectura.md`
- **Depends on:** T05, T09

- [x] Write the README entry point in Spanish.
- [x] State that this phase starts and validates only the internal network and PostgreSQL base.
- [x] State that authentication, users, doctors, gateway, and frontend belong to later branches.
- [x] Document shared-server logical isolation and the absence of host-published ports.
- [x] Document the mandatory order: database → internal services → gateway → frontend.
- [x] Link readers to configuration and operations documentation.

**Done when:** Searching `README.md` and `docs/arquitectura.md` finds the current-phase scope, later-branch statement, isolation model, and mandatory activation order.

## T18 — Document manual startup and operations

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-02, FR-11, FR-12
- **Files to create/modify:** `docs/operacion.md`
- **Depends on:** T12, T13, T14

- [x] Document prerequisite and configuration checks in Spanish.
- [x] Document manual startup of only `postgres` with the same project and environment file used by the script.
- [x] Document health verification with the 60-second limit.
- [x] Document normal shutdown and restart without volume removal.
- [x] Document failure cleanup, troubleshooting for configuration/prerequisite/readiness failures, and the explicit destructive-reset warning.
- [x] State that cleanup commands must not use `--volumes` except for an explicitly requested destructive reset.

**Done when:** Searching `docs/operacion.md` finds the manual Compose commands, the 60-second limit, normal shutdown/restart, troubleshooting, and the no-volume-removal cleanup rule.

## T19 — Add documentation contract tests

- **Estimate:** 25 minutes
- **Functional requirements covered:** FR-02, FR-11, FR-12
- **Files to create/modify:** `tests/infrastructure/test_documentation_contract.py`
- **Depends on:** T16, T17, T18

- [x] Assert that `README.md` and the three `docs/` files exist.
- [x] Assert key Spanish headings and required operational statements are present.
- [x] Assert the document set states current scope, later components, activation order, 60-second limit, cleanup, and manual equivalence.

**Done when:** `pytest tests/infrastructure/test_documentation_contract.py -q` passes.

## T20 — Verify restart persistence and idempotency

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-10
- **Files to create/modify:** `tests/infrastructure/test_postgres_isolation.py`
- **Depends on:** T07, T08, T09

- [x] Create a disposable probe table and marker row in one isolated test database.
- [x] Restart the isolated PostgreSQL service or project without removing its volume.
- [x] Verify the marker still exists.
- [x] Re-run startup provisioning checks and verify no duplicate databases or roles were created.
- [x] Drop the probe table before teardown.

**Done when:** `pytest -m integration tests/infrastructure/test_postgres_isolation.py -q -k restart` passes, with the marker preserved and the probe table removed by the test.

## T21 — Run final quality gates and scope audit

- **Estimate:** 30 minutes
- **Functional requirements covered:** FR-01 to FR-12
- **Files to inspect:** `AGENT.md`, `.env.example`, `.gitignore`, `docker-compose.yml`, `docs/`, `infra/postgres/init/`, `scripts/start.py`, `tests/infrastructure/`
- **Depends on:** T15, T19, T20

- [x] Run all non-integration tests.
- [x] Run all integration tests with Docker available.
- [x] Run Ruff check and Ruff format verification.
- [x] Render the Compose configuration and confirm no host-published PostgreSQL port.
- [x] Confirm no `.env`, secret, cache, runtime-data, or test-volume files are pending in Git.
- [x] Confirm no `services/`, `gateway/`, or `frontend/` runtime directory was created in this phase.

**Done when:** `pytest -m "not integration" -q`, `pytest -m integration -q`, `ruff check scripts tests`, and `ruff format --check scripts tests` all exit with code `0`, and `git status --short` shows no local secret or runtime-data files.
