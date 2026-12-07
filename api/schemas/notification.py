"""
Web Push notification schemas — VAPID key, subscription payload, test result,
plus the persisted in-app notification history.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class PushKeys(BaseModel):
    """Client encryption keys from a browser PushSubscription."""

    p256dh: str
    auth: str


class PushSubscriptionCreate(BaseModel):
    """A browser push subscription registered by the PWA."""

    endpoint: str = Field(..., max_length=500)
    keys: PushKeys
    user_agent: str = Field(default="", max_length=400)


class PushSubscriptionDelete(BaseModel):
    """Endpoint to unregister."""

    endpoint: str = Field(..., max_length=500)


class VapidKeyResponse(BaseModel):
    """Public VAPID key exposed to the browser to subscribe."""

    public_key: str | None = None
    configured: bool = False


class TestNotificationResult(BaseModel):
    """Diagnostic returned by the test endpoint so the PWA can tell where push breaks."""

    configured: bool = False
    subscriptions: int = 0
    delivered: int = 0
    failed: int = 0
    detail: str | None = None


class DemoEventIn(BaseModel):
    """A behavioural event beaconed from a live demo/video page (public, unauthenticated)."""

    demo_slug: str = Field(..., max_length=255)
    event: str = Field(..., max_length=64)
    label: str | None = Field(default=None, max_length=120)
    host: str | None = Field(default=None, max_length=255)
    seconds: int | None = None
    max_scroll: int | None = None
    # Free-text left by the prospect through the demo CTA banner (``demo_lead`` event).
    message: str | None = Field(default=None, max_length=1000)
    # Marketing channel that brought the visit ('email' / 'sms' / 'direct'), from the ``?src=`` link.
    channel: str | None = Field(default=None, max_length=16)
    browser_timezone: str | None = Field(default=None, max_length=64)
    browser_language: str | None = Field(default=None, max_length=35)
    is_automated_browser: bool = False


class NotificationOut(BaseModel):
    """One stored in-app notification, as returned to the settings history list."""

    id: int
    category: str
    module_key: str
    level: str
    title: str
    body: str
    url: str
    read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    """A page of the user's notification history plus the current unread count."""

    items: list[NotificationOut]
    unread_count: int


class NotificationTagOut(BaseModel):
    """The label naming a case at a glance (« Site piraté »), with its colour."""

    label: str
    tone: str


class NotificationFactOut(BaseModel):
    """One line of a case's facts."""

    label: str
    value: str


class NotificationLinkOut(BaseModel):
    """A page outside the dashboard to look at (the site, the ad)."""

    label: str
    url: str


class NotificationEvidenceOut(BaseModel):
    """What proves a case, line by line."""

    title: str
    items: list[str]


class NotificationScreenshotOut(BaseModel):
    """One photograph of a case: its problem brought into view, or its site on a computer or a phone."""

    view: Literal["problem", "desktop", "mobile"]
    label: str
    url: str
    full_url: str | None = None


class NotificationScreenshotsOut(BaseModel):
    """
    The photographs of a case's site: none to take, being taken, taken, or impossible (with the reason).

    ``taken_at`` says when the photographs shown were taken (naive UTC), None while there are none.
    """

    status: Literal["none", "pending", "ready", "failed"]
    items: list[NotificationScreenshotOut] = Field(default_factory=list)
    failure: str | None = None
    taken_at: datetime | None = None


class NotificationEmailOut(BaseModel):
    """
    Where the email of a case stands: it can be written, it cannot (why), it is planned, it left, or the owner said no.

    ``sent_label`` says what left, or when it will leave.
    """

    status: Literal["available", "unavailable", "scheduled", "sent", "declined"]
    recipient_email: str | None = None
    refusal: str | None = None
    sent_label: str | None = None


class NotificationCaseOut(BaseModel):
    """One case of a notification, described by its module."""

    key: str
    title: str
    subtitle: str | None = None
    tag: NotificationTagOut | None = None
    summary: str
    facts: list[NotificationFactOut] = Field(default_factory=list)
    links: list[NotificationLinkOut] = Field(default_factory=list)
    evidence: list[NotificationEvidenceOut] = Field(default_factory=list)
    website_url: str | None = None
    open_url: str | None = None
    screenshots: NotificationScreenshotsOut
    email: NotificationEmailOut | None = None


class NotificationDetailResponse(BaseModel):
    """A notification with everything its page shows: its cases, and where « Ouvrir » leads."""

    notification: NotificationOut
    module_label: str | None = None
    open_url: str | None = None
    open_label: str | None = None
    cases: list[NotificationCaseOut] = Field(default_factory=list)


class NotificationEmailDraftResponse(BaseModel):
    """The email a case asks for, written and ready to be read again before it leaves, and the signature it carries."""

    recipient_email: str
    recipient_name: str
    subject: str
    body: str
    is_written_by_model: bool
    signature_name: str | None = None


class NotificationEmailDraftRecipient(BaseModel):
    """Who the email being written goes to, and the signature it will carry."""

    recipient_email: str
    recipient_name: str
    signature_name: str | None = None


class NotificationEmailDraftProgress(BaseModel):
    """The email as Claude has written it so far, the last paragraph possibly unfinished."""

    subject: str
    body: str


class NotificationEmailDraftFailure(BaseModel):
    """Why the email could not be written, in French."""

    detail: str


class NotificationEmailSendTimeResponse(BaseModel):
    """
    When an email to a business can leave instead of now.

    ``morning_*`` is the next morning at 9 on a day emails are read, and how to say it (« demain à 9 h »).
    ``suggested_*`` is the time to propose first, both None when now is a good time to send.
    """

    suggested_send_at: datetime | None = None
    suggested_label: str | None = None
    morning_send_at: datetime | None = None
    morning_label: str | None = None


class NotificationEmailSendRequest(BaseModel):
    """The email of a case, as the owner kept it, and when to send it (now when ``send_at`` is None, naive UTC)."""

    subject: str = Field(..., min_length=1, max_length=300)
    body: str = Field(..., min_length=1, max_length=12000)
    send_at: datetime | None = None


class NotificationEmailSentResponse(BaseModel):
    """What left."""

    sent_label: str
