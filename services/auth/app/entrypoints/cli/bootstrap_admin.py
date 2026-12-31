"""Provisiona el administrador inicial del servicio de autenticación.

Uso desde ``services/auth``:

    python -m app.entrypoints.cli.bootstrap_admin

La cuenta se crea a partir de ``AUTH_BOOTSTRAP_ADMIN_EMAIL`` y
``AUTH_BOOTSTRAP_ADMIN_PASSWORD``. Si el email ya pertenece a un administrador,
la ejecución es idempotente. Códigos de salida: 0 creado o ya existente, 2
configuración/validación inválida, 3 el email pertenece a una cuenta no
administradora, 1 error inesperado de base de datos o ejecución.
"""

from __future__ import annotations

import sys

from pydantic import ValidationError

from app.application.dtos.user_dtos import RegisterUserInput
from app.application.use_cases.user import BootstrapAdminUseCase
from app.config import BootstrapAdminSettings, Settings
from app.domain.exceptions.user_exceptions import DuplicateEmailException
from app.infrastructure.db.session import create_engine_and_session_factory
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from app.infrastructure.services.argon2_password_hasher import Argon2PasswordHasher


def _invalid_fields(exc: ValidationError) -> str:
    fields = sorted(
        {
            ".".join(str(part) for part in error["loc"])
            for error in exc.errors()
        }
    )
    return ", ".join(field for field in fields if field) or "environment"


def _bootstrap(settings: Settings, email: str, password: str) -> int:
    engine = None
    session = None
    try:
        engine, session_factory = create_engine_and_session_factory(settings)
        session = session_factory()
        try:
            session.begin()
            repository = PostgresUserRepository(session)
            use_case = BootstrapAdminUseCase(
                repository,
                Argon2PasswordHasher(),
            )
            use_case.execute(email, password)
            session.commit()
        except DuplicateEmailException:
            session.rollback()
            print(
                "Bootstrap failed: email already belongs to a non-admin account.",
                file=sys.stderr,
            )
            return 3
        except Exception:
            session.rollback()
            raise
    except Exception:
        print("Bootstrap failed: unexpected error.", file=sys.stderr)
        return 1
    finally:
        if session is not None:
            session.close()
        if engine is not None:
            dispose = getattr(engine, "dispose", None)
            if callable(dispose):
                dispose()
    print("Admin bootstrap completed.")
    return 0


def main() -> int:
    """Valida la configuración y provisiona el administrador inicial."""
    try:
        settings = Settings()
        bootstrap_settings = BootstrapAdminSettings()
        credentials = RegisterUserInput(
            email=bootstrap_settings.bootstrap_admin_email,
            password=bootstrap_settings.bootstrap_admin_password.get_secret_value(),
        )
    except ValidationError as exc:
        print(
            f"Invalid configuration: {_invalid_fields(exc)}",
            file=sys.stderr,
        )
        return 2

    return _bootstrap(settings, credentials.email, credentials.password)


if __name__ == "__main__":
    raise SystemExit(main())
