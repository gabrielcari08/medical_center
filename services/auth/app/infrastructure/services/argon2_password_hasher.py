"""Implementación de hashing de contraseñas con Argon2id."""

from __future__ import annotations

from argon2 import PasswordHasher as Argon2CffiPasswordHasher
from argon2 import Type
from argon2.exceptions import Argon2Error, InvalidHashError

from app.domain.services.password_hasher import PasswordHasher

# Hash Argon2id válido usado para igualar tiempos cuando el email no existe.
DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$2hei92nGE7CNbmwE+rcMNg"
    "$4gf10VVhxr+OrqZ8PjtQi/RO1J+qIXaKftIhmY6eDpQ"
)


class Argon2PasswordHasher(PasswordHasher):
    """Servicio de hashing de contraseñas basado en Argon2id."""

    def __init__(
        self,
        time_cost: int = 3,
        memory_cost: int = 65536,
        parallelism: int = 4,
    ) -> None:
        self._hasher = Argon2CffiPasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            type=Type.ID,
        )

    def hash(self, password: str) -> str:
        """Genera un hash Argon2id con sal aleatoria."""
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        """Compara una contraseña con un hash y devuelve False si no coincide o es inválido."""
        try:
            return self._hasher.verify(password_hash, password)
        except (Argon2Error, InvalidHashError):
            return False
