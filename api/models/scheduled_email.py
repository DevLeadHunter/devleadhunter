"""
Scheduled email model — a message written now, sent later by the worker.

Three uses: answering a prospect's reply from the conversation drawer at a chosen
time (``kind = conversation_reply``), the email of a product module's
notification, sent the next morning (``kind = notification_email``), and an email
written from a module's own pages, sent through that module (``kind = module_email``). The row keeps
everything the send needs, so the worker replays the exact same path as an
immediate send.
"""

from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from core.database import UTF8MB4_TABLE_OPTIONS, Base


class ScheduledEmail(Base):
    """
    One email planned for an exact time.

    Attributes:
        id: Unique identifier
        user_id: Owner (the sender)
        kind: What the send is: ``conversation_reply``, ``notification_email`` or ``module_email``
        reply_id: The prospect reply being answered (conversation replies)
        notification_id: The notification whose case the email answers (notification emails)
        case_key: The case of that notification (notification emails), or the module's record (module emails)
        module_key: The module that sends the email (module emails)
        prospect_id: Prospect the email goes to, when known
        recipient_email: Address the email goes to
        subject: The subject as written (notification and module emails; a reply keeps its thread's)
        body_html: The message as written, without signature (added at send time), for conversation replies
        body_text: The text as written, paragraphs separated by a blank line (notification and module emails)
        scheduled_at: Planned send time (naive UTC)
        status: ``pending`` / ``sending`` / ``sent`` / ``failed`` / ``cancelled``
        email_log_id: The EmailLog created by the actual send
        error_message: Why the send failed
        sent_at: When it actually went out
        created_at: When it was planned
        updated_at: Last change
    """

    __tablename__ = "scheduled_emails"
    __table_args__ = (UTF8MB4_TABLE_OPTIONS,)

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="conversation_reply")
    reply_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    notification_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    case_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    module_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prospect_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    email_log_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(onupdate=datetime.utcnow, nullable=True)
