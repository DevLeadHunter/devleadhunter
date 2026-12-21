"""
A server error notifies the admins at most once every 10 minutes, and a caller hanging up before its request was read
is no server error at all.
"""

import asyncio
from collections.abc import Coroutine
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

import main
import services.notification_service as notification_module
from services.notification_service import NotificationService


@pytest.fixture
def error_notifications(monkeypatch: pytest.MonkeyPatch) -> tuple[NotificationService, list[str], list[str]]:
    """A notification service with one admin; returns it, the pushed bodies and the activity log titles."""
    service: NotificationService = NotificationService()
    pushed_bodies: list[str] = []
    logged_titles: list[str] = []

    async def record_push(*, body: str, **_details: Any) -> None:
        pushed_bodies.append(body)

    def record_activity(*, title: str, **_details: Any) -> None:
        logged_titles.append(title)

    monkeypatch.setattr(service, "_dispatch", record_push)
    monkeypatch.setattr(service, "_active_admin_ids", lambda _context: [1])
    monkeypatch.setattr(notification_module.activity_log_service, "record", record_activity)
    return service, pushed_bodies, logged_titles


def _notify_webhook_error(service: NotificationService) -> None:
    asyncio.run(
        service.notify_error(
            context="/api/v1/webhooks/resend",
            message="",
            tag="error:/api/v1/webhooks/resend",
            seconds_between_notifications=600,
        )
    )


def test_a_repeated_server_error_notifies_the_admins_once(
    error_notifications: tuple[NotificationService, list[str], list[str]],
) -> None:
    service, pushed_bodies, logged_titles = error_notifications

    for _ in range(5):
        _notify_webhook_error(service)

    assert len(pushed_bodies) == 1
    assert len(logged_titles) == 5


def test_the_same_error_notifies_again_once_the_time_between_notifications_is_over(
    error_notifications: tuple[NotificationService, list[str], list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    service, pushed_bodies, _logged_titles = error_notifications
    clock_seconds: float = 1000.0

    def read_clock() -> float:
        return clock_seconds

    monkeypatch.setattr(notification_module, "time", SimpleNamespace(monotonic=read_clock))

    _notify_webhook_error(service)
    clock_seconds += 599
    _notify_webhook_error(service)
    clock_seconds += 2
    _notify_webhook_error(service)

    assert len(pushed_bodies) == 2


def test_two_different_errors_both_notify(
    error_notifications: tuple[NotificationService, list[str], list[str]],
) -> None:
    service, pushed_bodies, _logged_titles = error_notifications

    _notify_webhook_error(service)
    asyncio.run(
        service.notify_error(
            context="/api/v1/prospects",
            message="boom",
            tag="error:/api/v1/prospects",
            seconds_between_notifications=600,
        )
    )

    assert len(pushed_bodies) == 2


def test_an_error_notifies_at_its_next_occurrence_when_the_admin_lookup_failed(
    error_notifications: tuple[NotificationService, list[str], list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    service, pushed_bodies, _logged_titles = error_notifications
    admin_lookups: list[list[int]] = [[], [1]]
    monkeypatch.setattr(service, "_active_admin_ids", lambda _context: admin_lookups.pop(0))

    _notify_webhook_error(service)
    _notify_webhook_error(service)

    assert len(pushed_bodies) == 1


def test_an_error_raised_without_time_between_notifications_notifies_every_time(
    error_notifications: tuple[NotificationService, list[str], list[str]],
) -> None:
    service, pushed_bodies, _logged_titles = error_notifications

    for visitor in ("a@client.test", "b@client.test"):
        asyncio.run(
            service.notify_error(
                context="Page contact", message=f"Message de {visitor} non transmis", tag="site-contact-failed"
            )
        )

    assert len(pushed_bodies) == 2


@pytest.fixture
def notified_errors(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The admin notifications the API's error handlers raise, recorded instead of sent."""
    notified: list[dict[str, Any]] = []

    def record_error(**details: Any) -> Coroutine[Any, Any, None]:
        notified.append(details)
        return asyncio.sleep(0)

    monkeypatch.setattr(main.notification_service, "notify_error", record_error)
    return notified


def _app_with_the_api_error_handlers() -> FastAPI:
    app: FastAPI = FastAPI()
    for exception_class, handler in main.app.exception_handlers.items():
        app.add_exception_handler(exception_class, handler)

    @app.post("/webhook-whose-caller-hung-up")
    async def webhook_whose_caller_hung_up() -> None:
        raise ClientDisconnect()

    @app.post("/crashing-route")
    async def crashing_route() -> None:
        raise RuntimeError("boom")

    return app


def test_a_caller_hanging_up_is_neither_a_server_error_nor_notified(notified_errors: list[dict[str, Any]]) -> None:
    client: TestClient = TestClient(_app_with_the_api_error_handlers())

    response = client.post("/webhook-whose-caller-hung-up")

    assert response.status_code == 499
    assert notified_errors == []


def test_a_crash_is_notified_per_route_and_error_type_at_most_every_10_minutes(
    notified_errors: list[dict[str, Any]],
) -> None:
    client: TestClient = TestClient(_app_with_the_api_error_handlers(), raise_server_exceptions=False)

    response = client.post("/crashing-route")

    assert response.status_code == 500
    assert [(details["tag"], details["seconds_between_notifications"]) for details in notified_errors] == [
        ("error:/crashing-route:RuntimeError", 600)
    ]
