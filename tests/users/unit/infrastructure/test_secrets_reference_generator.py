"""Pruebas unitarias del generador de referencias opacas."""

from __future__ import annotations

import re
from unittest.mock import patch

import pytest

from services.users.app.domain.services.reference_generator import OpaqueReferenceGenerator
from services.users.app.infrastructure.services.secrets_reference_generator import (
    SecretsReferenceGenerator,
)

_URL_SAFE_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def test_generator_implements_opaque_reference_generator_contract() -> None:
    assert isinstance(SecretsReferenceGenerator(), OpaqueReferenceGenerator)


def test_generate_uses_secrets_token_urlsafe_with_24_bytes() -> None:
    generator = SecretsReferenceGenerator()

    with patch(
        "services.users.app.infrastructure.services.secrets_reference_generator."
        "secrets.token_urlsafe",
        return_value="fixed-token",
    ) as token_urlsafe:
        result = generator.generate()

    token_urlsafe.assert_called_once_with(24)
    assert result == "fixed-token"


def test_generate_returns_url_safe_non_empty_reference_up_to_64_chars() -> None:
    generator = SecretsReferenceGenerator()

    for _ in range(200):
        reference = generator.generate()

        assert reference
        assert len(reference) <= 64
        assert _URL_SAFE_PATTERN.fullmatch(reference) is not None


def test_generate_returns_unique_values_over_many_calls() -> None:
    generator = SecretsReferenceGenerator()

    references = [generator.generate() for _ in range(1000)]

    assert len(set(references)) == 1000


def test_generate_accepts_no_inputs() -> None:
    generator = SecretsReferenceGenerator()

    with pytest.raises(TypeError):
        generator.generate("1234567", 42)  # type: ignore[call-arg]
