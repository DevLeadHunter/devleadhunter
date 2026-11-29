"""
Module case screenshots model — the photographs a product module's own page of a case shows (a site's sheet).

A notification keeps the photographs taken for it; a case's page keeps here the newest ones of the case, taken again
when the page is opened once they are a week old. Purged when the page has not been opened for 90 days.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database import UTF8MB4_TABLE_OPTIONS, Base


class ModuleCaseScreenshots(Base):
    """
    The photographs of one case of a product module, for the module's own page of it.

    Attributes:
        id: Unique identifier.
        user_id: Owner of the case.
        module_key: The module the case belongs to.
        case_key: The case, keyed as the module keys it on its notifications (« site-12 »).
        entry: The photographs as a notification's ``attachments`` keep a case's: status, version, website_url,
            started_at, items, failure.
        updated_at: Last time the photographs were asked for, taken or stored.
    """

    __tablename__ = "module_case_screenshots"
    __table_args__ = (
        UniqueConstraint("user_id", "module_key", "case_key", name="uq_module_case_screenshots_case"),
        UTF8MB4_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    case_key: Mapped[str] = mapped_column(String(128), nullable=False)
    entry: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False, index=True)
