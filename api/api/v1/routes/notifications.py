"""
Web Push notification routes — VAPID key, subscribe/unsubscribe, test.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.config import settings
from core.database import get_db
from core.product_modules.notification_detail import NotificationActionError
from models.notification import Notification
from models.push_subscription import PushSubscription
from models.user import User
from schemas.notification import (
    NotificationDetailResponse,
    NotificationEmailDraftFailure,
    NotificationEmailDraftProgress,
    NotificationEmailDraftRecipient,
    NotificationEmailDraftResponse,
    NotificationEmailSendRequest,
    NotificationEmailSendTimeResponse,
    NotificationEmailSentResponse,
    NotificationListResponse,
    NotificationOut,
    PushSubscriptionCreate,
    PushSubscriptionDelete,
    TestNotificationResult,
    VapidKeyResponse,
)
from services import push_service
from services.auth_service import get_current_user
from services.notification_detail_service import NotificationEmailDraftEvent, notification_detail_service

router = APIRouter(prefix="/notifications", tags=["notifications"])

_DRAFT_EVENT_NAMES: dict[type[BaseModel], str] = {
    NotificationEmailDraftRecipient: "recipient",
    NotificationEmailDraftProgress: "progress",
    NotificationEmailDraftResponse: "draft",
    NotificationEmailDraftFailure: "failure",
}
_SERVER_SENT_EVENTS_HEADERS: dict[str, str] = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def _server_sent_events(events: AsyncIterator[NotificationEmailDraftEvent]) -> AsyncIterator[str]:
    """
    The steps of an email being written, as server-sent events; a quiet spell sends a comment so no proxy cuts it.

    Args:
        events: The steps, None for a quiet spell.

    Returns:
        The ``text/event-stream`` lines.
    """
    async for event in events:
        if event is None:
            yield ": keep-alive\n\n"
            continue
        yield f"event: {_DRAFT_EVENT_NAMES[type(event)]}\ndata: {event.model_dump_json()}\n\n"


def _owned_notification(db: Session, user: User, notification_id: int) -> Notification:
    """
    One notification of the current user.

    Args:
        db: Database session.
        user: The authenticated user.
        notification_id: The notification.

    Returns:
        The notification row.

    Raises:
        HTTPException: 404 when the notification is unknown or owned by another user.
    """
    row: Notification | None = (
        db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == user.id).first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification introuvable")
    return row


@router.get("/vapid-key", response_model=VapidKeyResponse)
async def get_vapid_key(current_user: User = Depends(get_current_user)) -> Any:
    """
    Return the public VAPID key so the PWA can subscribe.

    Args:
        current_user: The authenticated user.

    Returns:
        The public key and whether push is configured server-side.
    """
    return VapidKeyResponse(
        public_key=settings.vapid_public_key,
        configured=push_service.is_configured(),
    )


@router.post("/subscribe", status_code=status.HTTP_204_NO_CONTENT)
async def subscribe(
    payload: PushSubscriptionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Register (or refresh) a browser push subscription for the current user.

    Args:
        payload: The browser PushSubscription.
        current_user: The authenticated user.
        db: Database session.
    """
    existing = db.query(PushSubscription).filter(PushSubscription.endpoint == payload.endpoint).first()
    if existing:
        existing.user_id = current_user.id
        existing.p256dh = payload.keys.p256dh
        existing.auth = payload.keys.auth
        existing.user_agent = payload.user_agent or ""
    else:
        db.add(
            PushSubscription(
                user_id=current_user.id,
                endpoint=payload.endpoint,
                p256dh=payload.keys.p256dh,
                auth=payload.keys.auth,
                user_agent=payload.user_agent or "",
            )
        )
    db.commit()


@router.post("/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(
    payload: PushSubscriptionDelete,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Remove a browser push subscription for the current user.

    Args:
        payload: The endpoint to unregister.
        current_user: The authenticated user.
        db: Database session.
    """
    db.query(PushSubscription).filter(
        PushSubscription.endpoint == payload.endpoint,
        PushSubscription.user_id == current_user.id,
    ).delete(synchronize_session=False)
    db.commit()


@router.post("/test", response_model=TestNotificationResult)
async def test_notification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """
    Send a test notification now and report the delivery outcome. A non-zero ``failed`` with the
    push service's HTTP status pinpoints the break: a 403/400 is a VAPID/key problem on the server,
    while ``delivered`` with nothing on the phone points at an iOS setting (PWA not installed).

    Args:
        current_user: The authenticated user.
        db: Database session.

    Returns:
        Configuration flag, subscription count, delivered/failed counts and any failure detail.
    """
    subscriptions = db.query(PushSubscription).filter(PushSubscription.user_id == current_user.id).count()
    result = push_service.send_push(
        db,
        current_user.id,
        "DevLeadHunter",
        "Notification de test 🔔",
        "/dashboard",
    )
    return TestNotificationResult(
        configured=push_service.is_configured(),
        subscriptions=subscriptions,
        delivered=result.delivered,
        failed=result.failed,
        detail="; ".join(result.details)[:300] or None,
    )


@router.get("/history", response_model=NotificationListResponse)
async def history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = 20,
    before: int | None = None,
) -> Any:
    """
    Return a page of the current user's notification history (newest first).

    Args:
        current_user: The authenticated user.
        db: Database session.
        limit: Page size (clamped to 1..50).
        before: Return notifications with an id strictly below this (cursor for "load more").

    Returns:
        The page of notifications and the current unread count.
    """
    query = db.query(Notification).filter(Notification.user_id == current_user.id)
    if before:
        query = query.filter(Notification.id < before)
    rows = query.order_by(Notification.id.desc()).limit(min(max(limit, 1), 50)).all()
    unread_count = (
        db.query(Notification).filter(Notification.user_id == current_user.id, Notification.read_at.is_(None)).count()
    )
    items: list[NotificationOut] = [notification_detail_service.notification_out(row) for row in rows]
    return NotificationListResponse(items=items, unread_count=unread_count)


@router.get("/email-send-time", response_model=NotificationEmailSendTimeResponse)
async def get_email_send_time(current_user: User = Depends(get_current_user)) -> Any:
    """
    When to send a case's email instead of now: the next morning at 9, past 8 pm, on a Sunday or a public holiday.

    Args:
        current_user: The authenticated user.

    Returns:
        The time to propose and how to say it, both None when now is a good time to send.
    """
    return notification_detail_service.suggested_send_time()


@router.get("/{notification_id}", response_model=NotificationOut)
async def get_notification(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """
    Return one notification of the current user (opened from a push tap).

    Args:
        notification_id: The notification to fetch.
        current_user: The authenticated user.
        db: Database session.

    Returns:
        The notification.

    Raises:
        HTTPException: 404 when the notification is unknown or owned by another user.
    """
    return notification_detail_service.notification_out(_owned_notification(db, current_user, notification_id))


@router.get("/{notification_id}/detail", response_model=NotificationDetailResponse)
async def get_notification_detail(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """
    Return everything a notification's page shows: its module's cases, their photographs and their email.

    Args:
        notification_id: The notification.
        current_user: The authenticated user.
        db: Database session.

    Returns:
        The notification, its cases, and where « Ouvrir » leads.
    """
    return await notification_detail_service.detail(db, _owned_notification(db, current_user, notification_id))


@router.post("/{notification_id}/cases/{case_key}/email-draft", response_model=NotificationEmailDraftResponse)
async def draft_case_email(
    notification_id: int,
    case_key: str,
    rewrite: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """
    The email a case of the notification asks for, to be read again before it leaves: the one already written,
    else a new one.

    Args:
        notification_id: The notification.
        case_key: The case.
        rewrite: True to have it written again, the kept one replaced.
        current_user: The authenticated user.
        db: Database session.

    Returns:
        The recipient, the subject, the text and the signature it carries.

    Raises:
        HTTPException: 409 when no email can leave for the case, with the reason in French.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        return await notification_detail_service.draft_email(db, row, case_key, should_rewrite=rewrite)
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/{notification_id}/cases/{case_key}/email-draft/stream")
async def stream_case_email_draft(
    notification_id: int,
    case_key: str,
    rewrite: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    Follow the email a case of the notification asks for while Claude writes it, as server-sent events.

    Events: ``recipient`` (who it goes to, its signature), ``progress`` (the subject and text so far), then ``draft``
    (the email to read again, the one already written straight away) or ``failure`` (why none could be written).
    Closing the stream never stops the writing: the email is kept on the notification.

    Args:
        notification_id: The notification.
        case_key: The case.
        rewrite: True to have it written again, the kept one replaced.
        current_user: The authenticated user.
        db: Database session.

    Returns:
        The ``text/event-stream`` response.

    Raises:
        HTTPException: 409 when no email can leave for the case, with the reason in French.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        events: AsyncIterator[NotificationEmailDraftEvent] = notification_detail_service.open_email_draft(
            db, row, case_key, should_rewrite=rewrite
        )
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return StreamingResponse(
        _server_sent_events(events), media_type="text/event-stream", headers=_SERVER_SENT_EVENTS_HEADERS
    )


@router.put("/{notification_id}/cases/{case_key}/email-draft", status_code=status.HTTP_204_NO_CONTENT)
async def save_case_email_draft(
    notification_id: int,
    case_key: str,
    payload: NotificationEmailSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Keep the owner's changes to the email of a case, so reopening it shows them.

    Args:
        notification_id: The notification.
        case_key: The case.
        payload: The subject and the text as the owner left them.
        current_user: The authenticated user.
        db: Database session.

    Raises:
        HTTPException: 409 when the email of the case was never written.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        notification_detail_service.save_email_draft(db, row, case_key, subject=payload.subject, body=payload.body)
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/{notification_id}/cases/{case_key}/email", response_model=NotificationEmailSentResponse)
async def send_case_email(
    notification_id: int,
    case_key: str,
    payload: NotificationEmailSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """
    Send the email of a case as the owner kept it, through the notification's module, now or at ``send_at``.

    Args:
        notification_id: The notification.
        case_key: The case.
        payload: The subject and the text kept, and when to send them.
        current_user: The authenticated user.
        db: Database session.

    Returns:
        What left, or when it will leave.

    Raises:
        HTTPException: 409 when the email cannot leave, with the reason in French.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        sent_label: str = await notification_detail_service.send_email(
            db, row, case_key, subject=payload.subject, body=payload.body, send_at=payload.send_at
        )
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return NotificationEmailSentResponse(sent_label=sent_label)


@router.put("/{notification_id}/cases/{case_key}/decline", status_code=status.HTTP_204_NO_CONTENT)
async def decline_case_email(
    notification_id: int,
    case_key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Keep the owner's « no email » on a case of the notification.

    Args:
        notification_id: The notification.
        case_key: The case.
        current_user: The authenticated user.
        db: Database session.

    Raises:
        HTTPException: 409 when the case is unknown or its email already left.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        notification_detail_service.decline(db, row, case_key)
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.delete("/{notification_id}/cases/{case_key}/scheduled-email", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_scheduled_case_email(
    notification_id: int,
    case_key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Call off the email planned for later on a case; the case offers its email again, as the owner left it.

    Args:
        notification_id: The notification.
        case_key: The case.
        current_user: The authenticated user.
        db: Database session.

    Raises:
        HTTPException: 409 when no email is planned on the case, or it already left or is leaving.
    """
    row: Notification = _owned_notification(db, current_user, notification_id)
    try:
        notification_detail_service.cancel_scheduled_email(db, row, case_key)
    except NotificationActionError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Mark every unread notification of the current user as read.

    Args:
        current_user: The authenticated user.
        db: Database session.
    """
    now = datetime.now(UTC).replace(tzinfo=None)
    db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.read_at.is_(None),
    ).update({Notification.read_at: now})
    db.commit()


@router.patch("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """
    Mark a single notification of the current user as read.

    Args:
        notification_id: The notification to mark read.
        current_user: The authenticated user.
        db: Database session.
    """
    now = datetime.now(UTC).replace(tzinfo=None)
    db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id == current_user.id,
        Notification.read_at.is_(None),
    ).update({Notification.read_at: now})
    db.commit()
