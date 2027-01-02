"""Repositorio PostgreSQL para usuarios de autenticación."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    UserNotFoundException,
)
from app.domain.repositories.user_repository import UserRepository
from app.infrastructure.db.models.user_model import UserModel


class PostgresUserRepository(UserRepository):
    """Implementa el contrato de usuarios sobre SQLAlchemy y PostgreSQL."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _to_entity(model: UserModel) -> User:
        return User(
            id=model.id,
            email=model.email,
            password_hash=model.password_hash,
            role=Role(model.role),
            created_at=model.created_at,
        )

    @staticmethod
    def _is_duplicate_email_error(error: IntegrityError) -> bool:
        original = error.orig
        diagnostics = getattr(original, "diag", None)
        return getattr(diagnostics, "constraint_name", None) == "uq_users_email"

    def get_by_id(self, user_id: int) -> User | None:
        """Obtiene un usuario por identificador o devuelve None."""
        model = self._session.get(UserModel, user_id)
        return None if model is None else self._to_entity(model)

    def get_by_ids(self, user_ids: Sequence[int]) -> list[User]:
        """Obtiene los usuarios existentes en una única consulta IN parametrizada."""
        if not user_ids:
            return []

        statement = select(UserModel).where(UserModel.id.in_(user_ids))
        models = self._session.execute(statement).scalars().all()
        return [self._to_entity(model) for model in models]

    def get_by_email(self, email: str) -> User | None:
        """Busca un usuario por email normalizado mediante coincidencia exacta."""
        statement = select(UserModel).where(UserModel.email == email)
        model = self._session.execute(statement).scalar_one_or_none()
        return None if model is None else self._to_entity(model)

    def list_all(self) -> list[User]:
        """Lista todos los usuarios ordenados por id ascendente."""
        statement = select(UserModel).order_by(UserModel.id.asc())
        models = self._session.execute(statement).scalars().all()
        return [self._to_entity(model) for model in models]

    def add(self, user: User) -> User:
        """Persiste un usuario nuevo dejando el commit al llamador."""
        if user.id is not None or user.created_at is not None:
            raise ValueError("a new user must not have id or created_at")

        model = UserModel(
            email=user.email,
            password_hash=user.password_hash,
            role=user.role.value,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            if self._is_duplicate_email_error(exc):
                raise DuplicateEmailException from exc
            raise
        self._session.refresh(model)
        return self._to_entity(model)

    def save(self, user: User) -> User:
        """Actualiza el rol mutable de un usuario existente sin hacer commit."""
        if user.id is None:
            raise UserNotFoundException

        model = self._session.get(UserModel, user.id)
        if model is None:
            raise UserNotFoundException

        model.role = user.role.value
        self._session.flush()
        self._session.refresh(model)
        return self._to_entity(model)

    def count_users_with_role_for_update(self, role: Role) -> int:
        """Cuenta y bloquea las filas del rol dentro de la transacción actual."""
        statement = (
            select(UserModel.id)
            .where(UserModel.role == role.value)
            .with_for_update()
        )
        user_ids = self._session.execute(statement).scalars().all()
        return len(user_ids)
