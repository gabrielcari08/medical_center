"""Pruebas unitarias del adaptador HTTP del directorio de citas."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from services.users.app.domain.exceptions.integration_exceptions import (
    AppointmentsDirectoryUnavailableException,
)
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentsDirectory,
    AppointmentSummary,
)
from services.users.app.infrastructure.services import (
    httpx_appointments_directory as module,
)
from services.users.app.infrastructure.services.httpx_appointments_directory import (
    HttpxAppointmentsDirectory,
)

BASE_URL = "http://appointments.internal.test"
TOKEN = "a-test-internal-service-token-with-at-least-32-characters"


def valid_item(**overrides: object) -> dict[str, object]:
    item: dict[str, object] = {
        "appointmentId": 9001,
        "scheduledAt": "2026-02-20T15:30:00+00:00",
        "status": "scheduled",
        "doctorId": 7,
        "doctorFullName": "Ana Torres",
        "specialtyName": "Cardiology",
        "patientId": 42,
    }
    item.update(overrides)
    return item


def build_directory(
    handler: httpx.MockTransportHandler,
    *,
    base_url: str | None = BASE_URL,
    timeout: float = 2.5,
    client: httpx.Client | None = None,
) -> tuple[HttpxAppointmentsDirectory, httpx.Client]:
    if client is None:
        client = httpx.Client(transport=httpx.MockTransport(handler))
    directory = HttpxAppointmentsDirectory(
        base_url=base_url,
        service_token=TOKEN,
        timeout_seconds=timeout,
        client=client,
    )
    return directory, client


def test_adapter_implements_appointments_directory_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"appointments": []}, request=request)

    directory, client = build_directory(handler)

    assert isinstance(directory, AppointmentsDirectory)
    client.close()


def test_list_for_patient_raises_without_network_when_base_url_is_unset() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"appointments": []}, request=request)

    directory, client = build_directory(handler, base_url=None)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    assert calls == []
    client.close()


def test_list_for_patient_raises_without_network_when_base_url_is_blank() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"appointments": []}, request=request)

    directory, client = build_directory(handler, base_url="   ")

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.DESC)
    assert calls == []
    client.close()


def test_list_for_patient_sends_expected_request_and_returns_valid_items() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "appointments": [
                    valid_item(),
                    valid_item(
                        appointmentId=9002,
                        scheduledAt="2026-02-21T10:00:00+02:00",
                        status="completed",
                        doctorId=8,
                        doctorFullName="Luis Perez",
                        specialtyName="Dermatology",
                    ),
                ]
            },
            request=request,
        )

    directory, client = build_directory(handler, base_url=f"{BASE_URL}/")
    result = directory.list_for_patient(42, AppointmentOrder.ASC)

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "GET"
    assert request.url.path == "/api/v1/appointments/internal/patients/42"
    assert request.url.params["order"] == "asc"
    assert request.headers["X-Internal-Service-Token"] == TOKEN
    assert result == [
        AppointmentSummary(
            appointment_id=9001,
            scheduled_at=datetime(2026, 2, 20, 15, 30, tzinfo=UTC),
            status="scheduled",
            doctor_id=7,
            doctor_full_name="Ana Torres",
            specialty_name="Cardiology",
            patient_id=42,
        ),
        AppointmentSummary(
            appointment_id=9002,
            scheduled_at=datetime(2026, 2, 21, 8, 0, tzinfo=UTC),
            status="completed",
            doctor_id=8,
            doctor_full_name="Luis Perez",
            specialty_name="Dermatology",
            patient_id=42,
        ),
    ]
    assert all(item.scheduled_at.utcoffset() == timedelta(0) for item in result)
    assert client.is_closed is False
    client.close()


def test_list_for_patient_sends_desc_order() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"appointments": []}, request=request)

    directory, client = build_directory(handler)

    assert directory.list_for_patient(77, AppointmentOrder.DESC) == []
    assert captured[0].url.params["order"] == "desc"
    client.close()


def test_list_for_patient_returns_empty_list_for_valid_empty_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"appointments": []}, request=request)

    directory, client = build_directory(handler)

    assert directory.list_for_patient(42, AppointmentOrder.ASC) == []
    client.close()


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 500, 503])
def test_list_for_patient_maps_non_2xx_to_unavailable(
    status_code: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            status_code,
            json={
                "error": "sensitive response body",
                "doctorFullName": "Ana Torres",
            },
            request=request,
        )

    directory, client = build_directory(handler)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(AppointmentsDirectoryUnavailableException) as exc_info:
            directory.list_for_patient(42, AppointmentOrder.ASC)

    assert len(calls) == 1
    assert TOKEN not in str(exc_info.value)
    assert "sensitive response body" not in str(exc_info.value)
    assert "Ana Torres" not in str(exc_info.value)
    assert TOKEN not in caplog.text
    assert "sensitive response body" not in caplog.text
    assert "Ana Torres" not in caplog.text
    client.close()


def test_list_for_patient_maps_timeout_to_unavailable_without_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out", request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    assert calls == 1
    client.close()


def test_list_for_patient_maps_transport_error_to_unavailable_without_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("connection failed", request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    assert calls == 1
    client.close()


def test_list_for_patient_maps_invalid_json_to_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"{invalid json",
            headers={"content-type": "application/json"},
            request=request,
        )

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    client.close()


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "not an object",
        None,
        {},
        {"appointments": None},
        {"appointments": {}},
        {"appointments": "not a list"},
        {"appointments": ["not an item"]},
        {"appointments": [None]},
    ],
)
def test_list_for_patient_rejects_malformed_payload_without_partial_result(
    payload: object,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    client.close()


@pytest.mark.parametrize(
    "item",
    [
        valid_item(appointmentId=None),
        valid_item(appointmentId="9001"),
        valid_item(appointmentId=True),
        valid_item(appointmentId=0),
        valid_item(appointmentId=-1),
        valid_item(appointmentId=1.5),
        valid_item(scheduledAt=None),
        valid_item(scheduledAt=123),
        valid_item(scheduledAt=""),
        valid_item(scheduledAt="not-a-date"),
        valid_item(scheduledAt="2026-02-20T15:30:00"),
        valid_item(scheduledAt="2026-02-20"),
        valid_item(status=None),
        valid_item(status=123),
        valid_item(status=""),
        valid_item(status="   "),
        valid_item(doctorId=None),
        valid_item(doctorId="7"),
        valid_item(doctorId=True),
        valid_item(doctorId=0),
        valid_item(doctorId=-7),
        valid_item(doctorId=7.5),
        valid_item(doctorFullName=None),
        valid_item(doctorFullName=123),
        valid_item(doctorFullName=""),
        valid_item(doctorFullName="   "),
        valid_item(specialtyName=None),
        valid_item(specialtyName=123),
        valid_item(specialtyName=""),
        valid_item(specialtyName="   "),
        valid_item(patientId=None),
        valid_item(patientId="42"),
        valid_item(patientId=True),
        valid_item(patientId=0),
        valid_item(patientId=-42),
        valid_item(patientId=43),
    ],
)
def test_list_for_patient_rejects_every_malformed_item_field(
    item: dict[str, object],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"appointments": [item]}, request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    client.close()


@pytest.mark.parametrize(
    "field",
    [
        "appointmentId",
        "scheduledAt",
        "status",
        "doctorId",
        "doctorFullName",
        "specialtyName",
        "patientId",
    ],
)
def test_list_for_patient_rejects_item_missing_required_field(field: str) -> None:
    item = valid_item()
    del item[field]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"appointments": [item]}, request=request)

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    client.close()


def test_list_for_patient_rejects_partial_list_when_later_item_is_invalid() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "appointments": [
                    valid_item(),
                    valid_item(appointmentId=9002, patientId=99),
                ]
            },
            request=request,
        )

    directory, client = build_directory(handler)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    client.close()


def test_list_for_patient_closes_owned_client_and_uses_configured_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances: list[FakeHttpxClient] = []

    class FakeHttpxClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout
            self.closed = False
            self.get_kwargs: dict[str, object] | None = None
            instances.append(self)

        def __enter__(self) -> FakeHttpxClient:
            return self

        def __exit__(self, *args: object) -> None:
            self.closed = True

        def get(self, url: str, **kwargs: object) -> httpx.Response:
            self.get_kwargs = kwargs
            return httpx.Response(
                200,
                json={"appointments": [valid_item()]},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr(module.httpx, "Client", FakeHttpxClient)
    directory = HttpxAppointmentsDirectory(BASE_URL, TOKEN, 9.5)

    result = directory.list_for_patient(42, AppointmentOrder.ASC)

    assert len(result) == 1
    assert len(instances) == 1
    owned_client = instances[0]
    assert owned_client.closed is True
    assert owned_client.timeout == 9.5
    assert owned_client.get_kwargs is not None
    assert owned_client.get_kwargs["timeout"] == 9.5


def test_list_for_patient_closes_owned_client_when_request_fails(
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

        def get(self, url: str, **kwargs: object) -> httpx.Response:
            raise httpx.ConnectError("failed", request=httpx.Request("GET", url))

    monkeypatch.setattr(module.httpx, "Client", FakeFailingClient)
    directory = HttpxAppointmentsDirectory(BASE_URL, TOKEN, 1.0)

    with pytest.raises(AppointmentsDirectoryUnavailableException):
        directory.list_for_patient(42, AppointmentOrder.ASC)
    assert len(instances) == 1
    assert instances[0].closed is True
