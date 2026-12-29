#!/bin/sh
set -eu

readonly AUTH_DB_NAME="auth_db"
readonly USERS_DB_NAME="users_db"
readonly DOCTORS_DB_NAME="doctors_db"

validate_identifier() {
    variable_name=$1
    value=$2

    case "$value" in
        ""|[0-9]*|*[!a-z0-9_]*)
            printf 'Invalid PostgreSQL identifier for %s\n' "$variable_name" >&2
            exit 1
            ;;
    esac

    if [ "${#value}" -gt 63 ]; then
        printf 'PostgreSQL identifier for %s exceeds 63 characters\n' "$variable_name" >&2
        exit 1
    fi
}

require_secret() {
    variable_name=$1
    value=$2

    if [ -z "$value" ]; then
        printf 'Required secret is missing: %s\n' "$variable_name" >&2
        exit 1
    fi

    case "$value" in
        change_me_*)
            printf 'Placeholder secret must be replaced: %s\n' "$variable_name" >&2
            exit 1
            ;;
    esac
}

psql_admin() {
    psql \
        -X \
        -v ON_ERROR_STOP=1 \
        --username "$POSTGRES_USER" \
        --dbname "$POSTGRES_DB" \
        "$@"
}

provision_role() {
    role_name=$1
    role_password=$2

    psql_admin \
        -v role_name="$role_name" \
        -v role_password="$role_password" <<'SQL'
SELECT format(
    'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L',
    :'role_name',
    :'role_password'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = :'role_name'
)
\gexec
ALTER ROLE :"role_name"
    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'role_password';
SQL
}

provision_database() {
    database_name=$1
    owner_name=$2

    psql_admin \
        -v database_name="$database_name" \
        -v owner_name="$owner_name" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I', :'database_name', :'owner_name')
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database WHERE datname = :'database_name'
)
\gexec
ALTER DATABASE :"database_name" OWNER TO :"owner_name";
SQL
}

isolate_service_database() {
    database_name=$1
    owner_name=$2
    other_role_one=$3
    other_role_two=$4

    psql_admin \
        -v database_name="$database_name" \
        -v owner_name="$owner_name" \
        -v other_role_one="$other_role_one" \
        -v other_role_two="$other_role_two" <<'SQL'
REVOKE CONNECT ON DATABASE :"database_name" FROM PUBLIC;
REVOKE CONNECT ON DATABASE :"database_name"
    FROM :"other_role_one", :"other_role_two";
GRANT CONNECT ON DATABASE :"database_name" TO :"owner_name";
SQL
}

lock_maintenance_database() {
    psql_admin \
        -v maintenance_database="$POSTGRES_DB" \
        -v auth_role="$AUTH_DB_USER" \
        -v users_role="$USERS_DB_USER" \
        -v doctors_role="$DOCTORS_DB_USER" <<'SQL'
REVOKE CONNECT ON DATABASE :"maintenance_database" FROM PUBLIC;
REVOKE CONNECT ON DATABASE :"maintenance_database"
    FROM :"auth_role", :"users_role", :"doctors_role";
SQL
}

POSTGRES_USER="${POSTGRES_USER:-}"
POSTGRES_DB="${POSTGRES_DB:-}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-}"
AUTH_DB_USER="${AUTH_DB_USER:-}"
AUTH_DB_PASSWORD="${AUTH_DB_PASSWORD:-}"
USERS_DB_USER="${USERS_DB_USER:-}"
USERS_DB_PASSWORD="${USERS_DB_PASSWORD:-}"
DOCTORS_DB_USER="${DOCTORS_DB_USER:-}"
DOCTORS_DB_PASSWORD="${DOCTORS_DB_PASSWORD:-}"

if [ -z "$POSTGRES_USER" ] || [ -z "$POSTGRES_DB" ]; then
    printf 'POSTGRES_USER and POSTGRES_DB are required\n' >&2
    exit 1
fi

validate_identifier "POSTGRES_USER" "$POSTGRES_USER"
validate_identifier "POSTGRES_DB" "$POSTGRES_DB"
validate_identifier "AUTH_DB_USER" "$AUTH_DB_USER"
validate_identifier "USERS_DB_USER" "$USERS_DB_USER"
validate_identifier "DOCTORS_DB_USER" "$DOCTORS_DB_USER"

require_secret "POSTGRES_PASSWORD" "$POSTGRES_PASSWORD"
require_secret "AUTH_DB_PASSWORD" "$AUTH_DB_PASSWORD"
require_secret "USERS_DB_PASSWORD" "$USERS_DB_PASSWORD"
require_secret "DOCTORS_DB_PASSWORD" "$DOCTORS_DB_PASSWORD"

provision_role "$AUTH_DB_USER" "$AUTH_DB_PASSWORD"
provision_role "$USERS_DB_USER" "$USERS_DB_PASSWORD"
provision_role "$DOCTORS_DB_USER" "$DOCTORS_DB_PASSWORD"

provision_database "$AUTH_DB_NAME" "$AUTH_DB_USER"
provision_database "$USERS_DB_NAME" "$USERS_DB_USER"
provision_database "$DOCTORS_DB_NAME" "$DOCTORS_DB_USER"

isolate_service_database \
    "$AUTH_DB_NAME" "$AUTH_DB_USER" "$USERS_DB_USER" "$DOCTORS_DB_USER"
isolate_service_database \
    "$USERS_DB_NAME" "$USERS_DB_USER" "$AUTH_DB_USER" "$DOCTORS_DB_USER"
isolate_service_database \
    "$DOCTORS_DB_NAME" "$DOCTORS_DB_USER" "$AUTH_DB_USER" "$USERS_DB_USER"

lock_maintenance_database
