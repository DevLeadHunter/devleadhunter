"""
The in-app history of a user's notifications: all of them, or the ones filed under the product module open in the
dashboard, so a module's list and its unread count tell only of that module.
"""

from __future__ import annotations

from typing import ClassVar

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from models.notification import Notification
from schemas.notification import NotificationListResponse
from services.notification_detail_service import notification_detail_service


class NotificationHistoryService:
    """Reads a user's notification history, one module's when named, and marks it read."""

    MAXIMUM_PAGE_SIZE: ClassVar[int] = 50

    def page(
        self, db: Session, user_id: int, *, module_key: str | None, before: int | None, limit: int
    ) -> NotificationListResponse:
        """
        A page of a user's notifications, newest first, with the count still unread.

        Args:
            db: Active database session.
            user_id: The owner of the notifications.
            module_key: The module whose notifications are kept (``websites`` for the core's own); None keeps them all.
            before: Keep the notifications with an id strictly below this one (the cursor of « load more »).
            limit: Page size, brought back between 1 and :attr:`MAXIMUM_PAGE_SIZE`.

        Returns:
            The page and the unread count, both within the same module.
        """
        conditions: list[ColumnElement[bool]] = self._conditions(user_id, module_key)
        query = select(Notification).where(*conditions)
        if before:
            query = query.where(Notification.id < before)
        rows = db.execute(
            query.order_by(Notification.id.desc()).limit(min(max(limit, 1), self.MAXIMUM_PAGE_SIZE))
        ).scalars()
        unread_count: int = db.execute(
            select(func.count()).select_from(Notification).where(*conditions, Notification.read_at.is_(None))
        ).scalar_one()
        return NotificationListResponse(
            items=[notification_detail_service.notification_out(row) for row in rows], unread_count=unread_count
        )

    def mark_all_read(self, db: Session, user_id: int, *, module_key: str | None) -> None:
        """
        Mark every unread notification of a user as read, one module's only when named.

        Args:
            db: Active database session.
            user_id: The owner of the notifications.
            module_key: The module whose notifications are marked; None marks them all.
        """
        db.execute(
            update(Notification)
            .where(*self._conditions(user_id, module_key), Notification.read_at.is_(None))
            .values(read_at=naive_utc_now())
            .execution_options(synchronize_session=False)
        )
        db.commit()

    @staticmethod
    def _conditions(user_id: int, module_key: str | None) -> list[ColumnElement[bool]]:
        """The conditions that keep a user's notifications, one module's when named."""
        conditions: list[ColumnElement[bool]] = [Notification.user_id == user_id]
        if module_key is not None:
            conditions.append(Notification.module_key == module_key)
        return conditions


notification_history_service = NotificationHistoryService()
