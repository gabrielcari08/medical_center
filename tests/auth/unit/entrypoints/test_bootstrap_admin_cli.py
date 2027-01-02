"""Pruebas unitarias de la CLI de aprovisionamiento del administrador inicial."""

from __future__ import annotations

import pytest
from app.domain.entities.user import Role, User
from app.entrypoints.cli import bootstrap_admin

from tests.auth.conftest import FakePasswordHasher, InMemoryUserRepository

ADMIN_EMAIL = "admin@medical-center.example"
ADMIN_PASSWORD_CANARY = "AdminPassCanary1"
DB_PASSWORD_CANARY = "db-secret-canary-9"
JWT_SECRET_CANARY = "jwt-secret-canary-0123456789abcdef"
INTERNAL_SERVICE_TOKEN_CANARY = "internal-token-canary-0123456789abcdef"
HASH_SECRET_CANARY = "existing-hash-canary"


class RecordingSession:
    """Sesión falsa que registra el ciclo de transacción."""

    def __init__(self, events: list[str], begin_error: Exception | None = None) -> None:
        self._events = events
        self._begin_error = begin_error

    def begin(self) -> None:
        self._events.append("begin")
        if self._begin_error is not None:
            raise self._begin_error

    def commit(self) -> None:
        self._events.append("commit")

    def rollback(self) -> None:
        self._events.append("rollback")

    def close(self) -> None:
        self._events.append("close")


class RecordingEngine:
    """Motor falso que registra su liberación."""

    def __init__(self, events: list[str]) -> None:
        self._events = events

    def dispose(self) -> None:
        self._events.append("dispose")


@pytest.fixture
def configured_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configura un entorno válido para la CLI."""
    monkeypatch.setenv("AUTH_DB_USER", "auth_service")
    monkeypatch.setenv("AUTH_DB_PASSWORD", DB_PASSWORD_CANARY)
    monkeypatch.setenv("AUTH_JWT_SECRET", JWT_SECRET_CANARY)
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", INTERNAL_SERVICE_TOKEN_CANARY)
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", ADMIN_PASSWORD_CANARY)


def install_fake_database(
    monkeypatch: pytest.MonkeyPatch,
    repository: InMemoryUserRepository,
    events: list[str],
    *,
    begin_error: Exception | None = None,
) -> None:
    """Sustituye la sesión SQLAlchemy por una implementación en memoria."""
    engine = RecordingEngine(events)

    def create_factory(_settings: object) -> tuple[RecordingEngine, object]:
        def make_session() -> RecordingSession:
            return RecordingSession(events, begin_error=begin_error)

        return engine, make_session

    monkeypatch.setattr(
        bootstrap_admin,
        "create_engine_and_session_factory",
        create_factory,
    )
    monkeypatch.setattr(
        bootstrap_admin,
        "PostgresUserRepository",
        lambda _session: repository,
    )


def install_fake_hasher(
    monkeypatch: pytest.MonkeyPatch,
) -> FakePasswordHasher:
    """Sustituye Argon2 por el hasher determinista compartido."""
    hasher = FakePasswordHasher()
    monkeypatch.setattr(bootstrap_admin, "Argon2PasswordHasher", lambda: hasher)
    return hasher


def test_module_documents_invocation() -> None:
    """La ayuda del módulo documenta la invocación desde services/auth."""
    assert "python -m app.entrypoints.cli.bootstrap_admin" in (
        bootstrap_admin.__doc__ or ""
    )


def test_main_creates_admin_and_exits_zero(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Crea el administrador normalizando el email y confirma la transacción."""
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", " Admin@Medical-Center.Example ")
    repository = InMemoryUserRepository()
    events: list[str] = []
    install_fake_database(monkeypatch, repository, events)
    hasher = install_fake_hasher(monkeypatch)

    exit_code = bootstrap_admin.main()

    assert exit_code == 0
    users = repository.list_all()
    assert len(users) == 1
    assert users[0].email == ADMIN_EMAIL
    assert users[0].role is Role.ADMIN
    assert users[0].password_hash == FakePasswordHasher._generate(ADMIN_PASSWORD_CANARY)
    assert hasher.hash_calls == [ADMIN_PASSWORD_CANARY]
    assert events == ["begin", "commit", "close", "dispose"]
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert ADMIN_PASSWORD_CANARY not in output
    assert HASH_SECRET_CANARY not in output
    assert DB_PASSWORD_CANARY not in output
    assert JWT_SECRET_CANARY not in output
    assert INTERNAL_SERVICE_TOKEN_CANARY not in output


def test_main_is_idempotent_when_admin_already_exists(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Un administrador existente termina con éxito sin rehash ni escritura."""
    repository = InMemoryUserRepository()
    existing = repository.seed(
        User(
            id=None,
            email=ADMIN_EMAIL,
            password_hash=HASH_SECRET_CANARY,
            role=Role.ADMIN,
            created_at=None,
        )
    )
    events: list[str] = []
    install_fake_database(monkeypatch, repository, events)
    hasher = install_fake_hasher(monkeypatch)

    exit_code = bootstrap_admin.main()

    assert exit_code == 0
    assert repository.list_all() == [existing]
    assert hasher.hash_calls == []
    assert repository.add_calls == []
    assert events == ["begin", "commit", "close", "dispose"]
    captured = capsys.readouterr()
    assert HASH_SECRET_CANARY not in captured.out + captured.err
    assert ADMIN_PASSWORD_CANARY not in captured.out + captured.err


def test_main_returns_three_when_email_belongs_to_non_admin(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Un email de usuario no administrador produce conflicto y rollback."""
    repository = InMemoryUserRepository()
    existing = repository.seed(
        User(
            id=None,
            email=ADMIN_EMAIL,
            password_hash=HASH_SECRET_CANARY,
            role=Role.PATIENT,
            created_at=None,
        )
    )
    events: list[str] = []
    install_fake_database(monkeypatch, repository, events)
    hasher = install_fake_hasher(monkeypatch)

    exit_code = bootstrap_admin.main()

    assert exit_code == 3
    assert repository.list_all()[0].role is Role.PATIENT
    assert repository.list_all()[0] == existing
    assert hasher.hash_calls == []
    assert events == ["begin", "rollback", "close", "dispose"]
    captured = capsys.readouterr()
    error_output = captured.err
    assert "non-admin" in error_output
    for secret in (
        ADMIN_PASSWORD_CANARY,
        HASH_SECRET_CANARY,
        DB_PASSWORD_CANARY,
        JWT_SECRET_CANARY,
        INTERNAL_SERVICE_TOKEN_CANARY,
    ):
        assert secret not in captured.out + captured.err


@pytest.mark.parametrize(
    ("variable", "value", "secret"),
    [
        ("AUTH_BOOTSTRAP_ADMIN_PASSWORD", "Short1", "Short1"),
        (
            "AUTH_BOOTSTRAP_ADMIN_PASSWORD",
            "change_me_bootstrap_canary",
            "change_me_bootstrap_canary",
        ),
        ("AUTH_BOOTSTRAP_ADMIN_PASSWORD", "NoDigitsCanary", "NoDigitsCanary"),
        (
            "AUTH_BOOTSTRAP_ADMIN_EMAIL",
            "not-an-email-canary",
            "not-an-email-canary",
        ),
        ("AUTH_JWT_SECRET", "short-jwt-secret-canary", "short-jwt-secret-canary"),
        ("AUTH_DB_PASSWORD", "change_me_db_secret_canary", "change_me_db_secret_canary"),
        (
            "INTERNAL_SERVICE_TOKEN",
            "short-internal-token-canary",
            "short-internal-token-canary",
        ),
        (
            "INTERNAL_SERVICE_TOKEN",
            "change_me_internal_service_token_minimum_32_characters",
            "change_me_internal_service_token_minimum_32_characters",
        ),
    ],
)
def test_main_rejects_invalid_config_before_opening_database(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variable: str,
    value: str,
    secret: str,
) -> None:
    """La configuración inválida termina con código 2 sin tocar la base de datos."""
    monkeypatch.setenv(variable, value)
    database_calls: list[object] = []

    def fail_if_called(settings: object) -> object:
        database_calls.append(settings)
        raise AssertionError("database factory must not be called")

    monkeypatch.setattr(
        bootstrap_admin,
        "create_engine_and_session_factory",
        fail_if_called,
    )

    exit_code = bootstrap_admin.main()

    assert exit_code == 2
    assert database_calls == []
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert secret not in output
    assert ADMIN_PASSWORD_CANARY not in output
    assert DB_PASSWORD_CANARY not in output
    assert JWT_SECRET_CANARY not in output
    assert "Invalid configuration" in captured.err


def test_main_rejects_missing_bootstrap_email_before_database(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """La falta de una variable obligatoria termina con código 2."""
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_EMAIL")
    database_calls: list[object] = []

    def fail_if_called(settings: object) -> object:
        database_calls.append(settings)
        raise AssertionError("database factory must not be called")

    monkeypatch.setattr(
        bootstrap_admin,
        "create_engine_and_session_factory",
        fail_if_called,
    )

    exit_code = bootstrap_admin.main()

    assert exit_code == 2
    assert database_calls == []
    captured = capsys.readouterr()
    assert "Invalid configuration" in captured.err
    assert ADMIN_PASSWORD_CANARY not in captured.out + captured.err


def test_main_returns_one_on_unexpected_database_error(
    configured_env: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Un error inesperado termina con código 1, rollback y sin filtrar secretos."""
    repository = InMemoryUserRepository()
    events: list[str] = []
    install_fake_database(
        monkeypatch,
        repository,
        events,
        begin_error=RuntimeError(f"connection failure {DB_PASSWORD_CANARY}"),
    )
    install_fake_hasher(monkeypatch)

    exit_code = bootstrap_admin.main()

    assert exit_code == 1
    assert repository.list_all() == []
    assert events == ["begin", "rollback", "close", "dispose"]
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "unexpected error" in captured.err
    assert DB_PASSWORD_CANARY not in output
    assert JWT_SECRET_CANARY not in output
    assert INTERNAL_SERVICE_TOKEN_CANARY not in output
    assert HASH_SECRET_CANARY not in output
