"""Pruebas unitarias del adaptador HTTP del directorio de cuentas."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.services.account_directory import (
    AccountDescriptor,
    AccountDirectory,
)
from services.users.app.infrastructure.services import (
    httpx_account_directory as module,
)
from services.users.app.infrastructure.services.httpx_account_directory import (
    HttpxAccountDirectory,
)

BASE_URL = "http://auth.internal.test"
TOKEN = "a-test-internal-service-token-with-at-least-32-characters"
ENDPOINT = "http://auth.internal.test/api/v1/auth/internal/accounts/lookup"


def build_directory(
    handler: httpx.MockTransportHandler,
    *,
    base_url: str = BASE_URL,
    timeout: float = 2.5,
) -> tuple[HttpxAccountDirectory, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    directory = HttpxAccountDirectory(
        base_url=base_url,
        service_token=TOKEN,
        timeout_seconds=timeout,
        client=client,
    )
    return directory, client


def test_adapter_implements_account_directory_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"accounts": []}, request=request)

    directory, client = build_directory(handler)

    assert isinstance(directory, AccountDirectory)
    client.close()


def test_lookup_sends_expected_request_and_does_not_close_injected_client() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "accounts": [
                    {"id": 1, "role": "patient"},
                    {"id": 2, "role": "doctor"},
                ]
            },
            request=request,
        )

    directory, client = build_directory(handler, base_url="http://auth.internal.test/")
    result = directory.lookup([1, 2, 3])

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == ENDPOINT
    assert request.headers["X-Internal-Service-Token"] == TOKEN
    assert json.loads(request.content) == {"accountIds": [1, 2, 3]}
    assert result == {
        1: AccountDescriptor(account_id=1, has_patient_role=True),
        2: AccountDescriptor(account_id=2, has_patient_role=False),
    }
    assert client.is_closed is False
    client.close()


def test_lookup_maps_missing_and_non_patient_accounts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "accounts": [
                    {"id": 10, "role": "patient"},
                    {"id": 20, "role": "admin"},
                    {"id": 30, "role": "receptionist"},
                ]
            },
            request=request,
        )

    directory, client = build_directory(handler)

    assert directory.lookup([10, 20, 30, 40]) == {
        10: AccountDescriptor(account_id=10, has_patient_role=True),
        20: AccountDescriptor(account_id=20, has_patient_role=False),
        30: AccountDescriptor(account_id=30, has_patient_role=False),
    }
    client.close()


def test_lookup_returns_empty_mapping_for_empty_accounts_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"accounts": []}, request=request)

    directory, client = build_directory(handler)

    assert directory.lookup([1, 2, 3]) == {}
    client.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(400, json={"error": "bad request"}),
        httpx.Response(401, json={"error": "invalid internal token"}),
        httpx.Response(403, json={"error": "forbidden"}),
        httpx.Response(500, json={"error": "server error"}),
    ],
)
def test_lookup_maps_non_2xx_response_to_unavailable(
    response: httpx.Response,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            response.status_code,
            content=response.content,
            headers=response.headers,
            request=request,
        )

    directory, client = build_directory(handler)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(AccountDirectoryUnavailableException) as exc_info:
            directory.lookup([1])

    assert TOKEN not in str(exc_info.value)
    assert TOKEN not in caplog.text
    assert "invalid internal token" not in str(exc_info.value)
    client.close()


def test_lookup_maps_timeout_to_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AccountDirectoryUnavailableException):
        directory.lookup([1])
    client.close()


def test_lookup_maps_transport_error_to_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AccountDirectoryUnavailableException):
        directory.lookup([1])
    client.close()


def test_lookup_maps_invalid_json_to_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"{not valid json",
            headers={"content-type": "application/json"},
            request=request,
        )

    directory, client = build_directory(handler)

    with pytest.raises(AccountDirectoryUnavailableException):
        directory.lookup([1])
    client.close()


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "not an object",
        None,
        {},
        {"accounts": None},
        {"accounts": {}},
        {"accounts": "not a list"},
        {"accounts": ["not an item"]},
        {"accounts": [{"role": "patient"}]},
        {"accounts": [{"id": 1}]},
        {"accounts": [{"id": True, "role": "patient"}]},
        {"accounts": [{"id": "1", "role": "patient"}]},
        {"accounts": [{"id": 0, "role": "patient"}]},
        {"accounts": [{"id": -1, "role": "patient"}]},
        {"accounts": [{"id": 1.5, "role": "patient"}]},
        {"accounts": [{"id": 1, "role": None}]},
        {"accounts": [{"id": 1, "role": ""}]},
        {"accounts": [{"id": 1, "role": "unknown"}]},
        {"accounts": [{"id": 99, "role": "patient"}]},
        {
            "accounts": [
                {"id": 1, "role": "patient"},
                {"id": 1, "role": "doctor"},
            ]
        },
        {
            "accounts": [
                {"id": 1, "role": "patient"},
                {"id": 2, "role": "invalid"},
            ]
        },
    ],
)
def test_lookup_rejects_malformed_payload_without_partial_result(
    payload: object,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AccountDirectoryUnavailableException):
        directory.lookup([1, 2])
    client.close()


def test_lookup_closes_owned_client_and_uses_configured_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances: list[FakeHttpxClient] = []

    class FakeHttpxClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout
            self.closed = False
            self.post_kwargs: dict[str, object] | None = None
            instances.append(self)

        def __enter__(self) -> FakeHttpxClient:
            return self

        def __exit__(self, *args: object) -> None:
            self.closed = True

        def post(self, url: str, **kwargs: object) -> httpx.Response:
            self.post_kwargs = kwargs
            return httpx.Response(
                200,
                json={"accounts": [{"id": 1, "role": "patient"}]},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(module.httpx, "Client", FakeHttpxClient)
    directory = HttpxAccountDirectory(BASE_URL, TOKEN, 7.5)

    assert directory.lookup([1]) == {
        1: AccountDescriptor(account_id=1, has_patient_role=True)
    }
    assert len(instances) == 1
    owned_client = instances[0]
    assert owned_client.closed is True
    assert owned_client.timeout == 7.5
    assert owned_client.post_kwargs is not None
    assert owned_client.post_kwargs["timeout"] == 7.5


def test_lookup_closes_owned_client_when_request_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances: list[FakeFailingClient] = []

    class FakeFailingClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout
            self.closed = False
            instances.append(self)

        def __enter__(self) -> FakeFailingClient:
            return self

        def __exit__(self, *args: object) -> None:
            self.closed = True

        def post(self, url: str, **kwargs: object) -> httpx.Response:
            raise httpx.ConnectError("failed", request=httpx.Request("POST", url))

    monkeypatch.setattr(module.httpx, "Client", FakeFailingClient)
    directory = HttpxAccountDirectory(BASE_URL, TOKEN, 1.0)

    with pytest.raises(AccountDirectoryUnavailableException):
        directory.lookup([1])
    assert len(instances) == 1
    assert instances[0].closed is True
