# Feature Specification: System Initialization

## 1. Objective

Establish a secure, reproducible, and documented foundation for the Medical Center repository before any business functionality is built.

The initialization must solve four problems:

- A new collaborator has no reliable way to configure and start the environment from a clean checkout.
- Local secrets and runtime data can accidentally be committed to version control.
- Services can accidentally share credentials or reach data that does not belong to them.
- Project rules, operational steps, and security boundaries are not documented in a consistent place.

Success means that a collaborator can configure the environment from a tracked template, start it either through an optional automation or through documented manual steps, and validate the base infrastructure reliably.

In this phase, only the base structure is started and validated: a private internal network and a shared internal database server containing three isolated databases (authentication, users, and doctors) with dedicated credentials. The gateway, frontend, and the three services are not started or validated in this phase; they will be implemented in their respective branches. Incomplete or unsafe configuration stops the startup before any component is launched.

## 2. Use Cases & User Flow

### Actors

- **Repository maintainer:** owns the initialization baseline, documentation, agent rules, and environment template.
- **Operator / developer:** configures and starts the local environment, reviews failures, and stops or restarts it.
- **Contributor / agent:** follows the documented rules, workflow, and security boundaries when working on the project.

### Main flow (Happy Path)

1. An operator clones the repository and reads the initial documentation.
2. The documentation explains prerequisites, the scope of this phase, the future components, the network and data isolation model, and the available startup paths.
3. The operator creates a local configuration from the tracked template and supplies every required value, including a distinct credential for each service database.
4. The operator either runs the optional startup automation or follows the documented manual startup steps.
5. The startup performs a preflight validation of prerequisites and configuration.
6. The environment provisions a private internal network, starts the internal database server, and creates one isolated database and one dedicated credential set for each future service: authentication, users, and doctors.
7. The startup waits for the database server to become healthy, with a maximum wait of 60 seconds.
8. The startup reports success only when the database server is healthy within that limit.
9. No gateway, frontend, or internal service is started in this phase.
10. The database server is not reachable from the host. No public application endpoint exists in this phase.
11. Each database credential can access only its own database and is denied access to the other two.
12. The operator can stop, restart, and diagnose the base infrastructure using the documented procedures.
13. In subsequent phases, once the services, gateway, and frontend exist, they must follow the mandatory activation order defined in this specification.

## 3. Business Rules

### Scope and boundaries

- This phase delivers infrastructure configuration, repository exclusions, agent rules, initial documentation, and optional startup automation.
- This phase provisions, starts, and validates only the private internal network and the internal database server with one isolated database per service.
- The gateway, frontend, authentication service, users service, and doctors service are out of scope for execution in this phase. They will be implemented and validated in their respective branches.
- This phase does not deliver business logic, API endpoints, application skeletons, database schemas, migrations, seed data, or test fixtures. It only creates the empty service databases and their dedicated credentials.
- The future topology covers three data-bearing services (authentication, users, and doctors), one gateway, and one frontend.
- The mandatory activation order for all phases is:
  1. The database server, until it is healthy.
  2. The internal services: authentication, users, and doctors.
  3. The gateway.
  4. The frontend.
- A later group must not start until every required component of the preceding group is healthy.
- The maximum readiness wait is 60 seconds for the database server in this phase. In future phases, the maximum readiness wait is 60 seconds per component.
- If the readiness limit is exceeded without success, the startup aborts, cleans up everything it started during the attempt, preserves persisted data, and returns an error.
- The three service databases share one internal database server, but each has its own separate database and its own credentials. The database server's administrative credentials must not be given to application services.
- Database isolation is logical: separate databases and least-privilege credentials on a shared server. Engine-level or host-level isolation per service is not part of this phase.
- The database server and all internal services must remain reachable only from the private environment network. Only the gateway and frontend may be exposed to the host once they are implemented.
- In this phase, no component may be published to the host.
- No service may be granted access to another service's database. Cross-database access must be denied.
- The initialization is a local development baseline. Production deployment, external secret management, backups, high availability, monitoring, and disaster recovery are out of scope.

### Configuration and secrets

- The repository must track an environment template with placeholders and local-safe defaults for non-secret values.
- All required values must be explicitly provided in local configuration before startup. The startup must not silently substitute defaults or generate secrets for required secret values.
- A missing, empty, or still-placeholder required value must block startup before any network or database resource is created.
- Validation errors must identify the affected configuration key and the reason it is invalid. They must never print secret values.
- Real secrets, local environment files, generated runtime data, and persisted database data must be excluded from version control. Only the template may be tracked.
- Each future service must receive only the database credentials it needs. Shared or administrative database credentials are forbidden in service configuration.
- The agent rules must document language and naming conventions, responsibility boundaries, the spec-first and explicit-approval workflow, security restrictions, and the project's definition of done.

### Startup automation

- The startup automation is optional. The same base topology and security boundaries must be achievable through documented manual steps.
- Preflight must verify the availability of required runtime prerequisites and the validity of the configuration before provisioning or starting anything.
- If any preflight check fails, no network, database server, or database may be created or started, and the command must return a failure result with an actionable message.
- In this phase, startup must start only the internal network and the database server, wait up to 60 seconds for the database server to become healthy, and then return success.
- Startup must not report success while the database server is unhealthy.
- If the database server exits, fails to become healthy, or exceeds the 60-second limit, the startup must abort, remove the resources it started during the attempt, preserve persisted data, report the failing component and cause, and return a failure result.
- In future phases, the same rules apply to each added component with a 60-second limit per component, respecting the mandatory activation order.
- When a component in a later group fails or exceeds its readiness limit, the startup must abort, clean up what it started during that attempt, preserve persisted data, and must not start any subsequent group.
- The startup must not retry automatically after a failure; the operator fixes the cause and runs it again.
- Startup validation must reject any configuration that attempts to publish the current database server or any future internal service to the host.
- Re-running startup with a valid configuration must not create duplicate databases, duplicate users, or duplicate network resources, and must not delete previously persisted data.
- Normal shutdown and failure cleanup must preserve persisted data. Removing persisted data must require an explicit operator action.
- Health checks, logs, and error messages must not expose secret values.

### Documentation

- Primary project documentation must be written in Spanish.
- Initial documentation must cover prerequisites, the scope of this phase, the components planned for later phases, the network and data isolation model, configuration of local values, startup through both available paths, shutdown, restart, troubleshooting, and the rules for contributors and agents.
- Documentation must clearly state that only the internal network and the three databases are started and validated in this phase, and that the services, gateway, and frontend are implemented in their respective branches.
- Documentation must state the mandatory activation order, the 60-second readiness limit per component, and the abort/cleanup behavior on failure.
- Documentation must clearly state what is out of scope for this phase so that collaborators do not assume that business services, schemas, or production hardening already exist.
- Operational documentation must include the expected result of a successful startup and the typical causes of configuration, prerequisite, and readiness failures.

## 4. Scenarios

### Success scenarios (Well)

**W1 — Safe onboarding from a clean checkout**
- **Context:** The repository has just been cloned, no local configuration exists, and no environment components are running.
- **When:** A collaborator follows the initial documentation and creates local configuration from the tracked template with valid values.
- **Then:** The collaborator has a complete list of required values, the local configuration is not tracked by version control, and the template remains unchanged with placeholders only.

**W2 — Successful base startup through the optional automation**
- **Context:** Required runtime prerequisites are available and the local configuration contains valid values with distinct credentials for authentication, users, and doctors.
- **When:** The operator runs the optional startup automation.
- **Then:** Preflight passes, the private internal network and shared database server are provisioned, one isolated database and dedicated credential set exist for each service, the database server becomes healthy within 60 seconds, the startup reports success without printing secrets, and no gateway, frontend, or internal service is started.

**W3 — Successful base startup through manual steps**
- **Context:** The operator chooses not to use the optional automation.
- **When:** The operator follows the documented manual startup procedure with a valid configuration.
- **Then:** The resulting internal network, database server, three isolated databases, credentials, non-exposure to the host, and documented readiness verification are equivalent to those produced by the optional automation.

**W4 — Data and network isolation while the base is running**
- **Context:** The base infrastructure is running with the database server and the three databases provisioned.
- **When:** Each database credential is used to connect, and the operator probes the environment from the host.
- **Then:** Each credential reaches only its own database, cross-database access is denied, the database server is unreachable from the host, and no public application endpoint is exposed.

**W5 — Safe restart with existing data**
- **Context:** The base infrastructure has run before and contains persisted data.
- **When:** The operator stops it and starts it again with the same valid configuration.
- **Then:** Existing data is preserved, no duplicate databases or credentials are created, and the database server becomes healthy within 60 seconds.

**W6 — Prevented exposure of local secrets**
- **Context:** A collaborator creates a local configuration containing real credentials.
- **When:** The collaborator inspects the pending version-control changes.
- **Then:** The local configuration and generated runtime or database data do not appear as files to commit, while only the placeholder template is tracked.

**W7 — Mandatory order in a future phase**
- **Context:** The database server is available and a later phase adds some of the internal services, the gateway, or the frontend.
- **When:** Startup runs for that phase.
- **Then:** The database server becomes healthy first, then the internal services are validated, then the gateway, and finally the frontend, with each component becoming healthy within its 60-second limit before the next group starts.

### Failure scenarios (Bad)

**B1 — Missing or placeholder configuration**
- **Context:** The local configuration is missing a required value or still contains an example placeholder for a secret.
- **When:** The operator attempts to start the base environment.
- **Then:** Startup is blocked before any network or database resource is created, the error identifies the invalid key and the reason without revealing secret values, and the command returns a failure result.

**B2 — Unavailable runtime prerequisite**
- **Context:** A required runtime prerequisite is unavailable on the host.
- **When:** The operator runs the optional startup automation.
- **Then:** Preflight fails before provisioning or starting anything, the error names the missing prerequisite, and the command returns a failure result.

**B3 — Database readiness timeout or failure**
- **Context:** Preflight passes, but the database server exits or does not become healthy within 60 seconds.
- **When:** The startup detects the failure or the 60-second limit is reached.
- **Then:** The startup aborts, cleans up the resources it started during the attempt, preserves persisted data, reports the failing component and cause without secrets, does not start any other component, does not retry automatically, and returns a failure result.

**B4 — Failure or timeout in a future component**
- **Context:** The database server is healthy and a later phase is starting the internal services, the gateway, or the frontend.
- **When:** A component exits, fails to become healthy, or exceeds its 60-second limit.
- **Then:** The startup aborts, cleans up what it started during that attempt, preserves persisted data, does not start any subsequent group, reports the failing component and cause without secrets, does not retry automatically, and returns a failure result.

**B5 — Attempted cross-database access**
- **Context:** The base infrastructure is running and a credential belongs to only one service database.
- **When:** That credential attempts to access one of the other service databases.
- **Then:** The database server denies the access and no data from the other database is exposed.

**B6 — Attempted host exposure of internal services**
- **Context:** Configuration is being prepared or validated.
- **When:** The configuration attempts to publish the database server or a future internal service to the host.
- **Then:** Validation rejects the configuration before startup and explains that only the gateway and frontend may be host-reachable once implemented.

**B7 — Base operation without the optional automation**
- **Context:** The optional startup automation is unavailable or intentionally not used.
- **When:** The operator follows the documented manual procedure.
- **Then:** The operator can still achieve the required base topology and checks the documented readiness conditions within the 60-second limit; any missing or invalid configuration remains identifiable through the documented validation steps.
