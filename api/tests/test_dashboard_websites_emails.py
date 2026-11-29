"""The websites home page counts the websites module's emails only, never those a product module sent."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from api.v1.routes.dashboard import dashboard_activity, dashboard_stats
from api.v1.routes.email_health import email_health_trends
from core.product_modules.contract import WEBSITES_MODULE_KEY
from models.email_log import EmailLog
from models.user import User
from schemas.dashboard import ActivityPoint, DashboardActivityResponse, DashboardStatsResponse


def _owner(db: Session) -> User:
    owner = User(name="Camille Durand", email="camille@example.com", hashed_password="x")
    db.add(owner)
    db.commit()
    return owner


def _email(db: Session, owner: User, module_key: str, *, is_opened: bool) -> None:
    sent_at: datetime = datetime.utcnow()
    db.add(
        EmailLog(
            user_id=owner.id,
            recipient_email=f"{module_key}@example.com",
            subject="Votre site",
            body_html="<p>Bonjour</p>",
            status="sent",
            provider="resend",
            sent_at=sent_at,
            opened_at=sent_at if is_opened else None,
            module_key=module_key,
        )
    )
    db.commit()


def _owner_with_websites_and_module_emails(db: Session) -> User:
    owner = _owner(db)
    _email(db, owner, WEBSITES_MODULE_KEY, is_opened=True)
    _email(db, owner, WEBSITES_MODULE_KEY, is_opened=False)
    _email(db, owner, "site-care", is_opened=True)
    _email(db, owner, "missions", is_opened=True)
    return owner


def test_the_home_page_figures_leave_the_modules_emails_out(db: Session) -> None:
    owner = _owner_with_websites_and_module_emails(db)

    stats: DashboardStatsResponse = asyncio.run(dashboard_stats(period_days=0, current_user=owner, db=db))
    activity: DashboardActivityResponse = asyncio.run(dashboard_activity(days=1, current_user=owner, db=db))

    today: ActivityPoint = activity.days[-1]
    assert (stats.emails_sent, stats.emails_opened, stats.open_rate) == (2, 1, 50.0)
    assert (today.sent, today.opened) == (2, 1)


def test_the_home_page_email_chart_leaves_the_modules_emails_out(db: Session) -> None:
    owner = _owner_with_websites_and_module_emails(db)

    home_chart: dict[str, Any] = asyncio.run(
        email_health_trends(period_days=30, module_key=WEBSITES_MODULE_KEY, current_user=owner, db=db)
    )
    email_health_chart: dict[str, Any] = asyncio.run(
        email_health_trends(period_days=30, module_key=None, current_user=owner, db=db)
    )

    home_today: dict[str, Any] = home_chart["days"][-1]
    assert (home_today["sent"], home_today["opened"]) == (2, 1)
    assert email_health_chart["days"][-1]["sent"] == 4
