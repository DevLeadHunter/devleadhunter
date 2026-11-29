"""``GET /dashboard/coverage/prospects``: a map zone lists its own country's prospects, and a module sees only its own emails."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy.orm import Session

from api.v1.routes.dashboard import coverage_zone_prospects
from core.clock import naive_utc_now
from core.product_modules.contract import WEBSITES_MODULE_KEY
from enums.demo_site_status import DemoSiteStatus
from enums.order_status import OrderStatus
from models.demo_site import DemoSite
from models.email_log import EmailLog
from models.order import Order
from models.prospect_db import ProspectDB
from models.user import User
from schemas.dashboard import CoverageProspectRow


def _owner(db: Session) -> User:
    owner = User(name="Camille Durand", email="camille@example.com", hashed_password="x")
    db.add(owner)
    db.commit()
    return owner


def _prospect(db: Session, owner: User, name: str, city: str, country: str) -> ProspectDB:
    prospect = ProspectDB(
        name=name,
        city=city,
        country=country,
        category="Paysagiste",
        source="google",
        confidence=2,
        user_id=owner.id,
    )
    db.add(prospect)
    db.commit()
    return prospect


def _zone_rows(
    db: Session, owner: User, country: str | None, module_key: str | None = None
) -> list[CoverageProspectRow]:
    response = asyncio.run(
        coverage_zone_prospects(
            cities=["Laval"],
            country=country,
            scope="me",
            member_id=None,
            categories=None,
            module_key=module_key,
            limit=300,
            current_user=owner,
            db=db,
        )
    )
    return response.items


def _zone_names(db: Session, owner: User, country: str | None) -> list[str]:
    return [row.name for row in _zone_rows(db, owner, country)]


def _two_lavals(db: Session) -> User:
    owner = _owner(db)
    _prospect(db, owner, "Jardins de la Mayenne", "Laval", "FR")
    _prospect(db, owner, "Paysages d'avant la colonne pays", "Laval", "")
    _prospect(db, owner, "Paysagement Rive-Nord", "Laval", "CA")
    return owner


def test_a_quebec_zone_leaves_the_french_laval_out(db: Session) -> None:
    owner = _two_lavals(db)
    assert _zone_names(db, owner, "CA") == ["Paysagement Rive-Nord"]


def test_a_french_zone_counts_the_rows_saved_before_the_country_existed(db: Session) -> None:
    owner = _two_lavals(db)
    assert _zone_names(db, owner, "fr") == ["Jardins de la Mayenne", "Paysages d'avant la colonne pays"]


def test_a_zone_without_country_keeps_every_homonym(db: Session) -> None:
    owner = _two_lavals(db)
    assert len(_zone_names(db, owner, None)) == 3


def _email(db: Session, owner: User, prospect: ProspectDB, module_key: str, *, is_clicked: bool) -> None:
    sent_at = naive_utc_now()
    db.add(
        EmailLog(
            user_id=owner.id,
            prospect_id=prospect.id,
            recipient_email="contact@example.com",
            subject="Votre site",
            body_html="<p>Bonjour</p>",
            status="sent",
            provider="resend",
            sent_at=sent_at,
            opened_at=sent_at,
            clicked_at=sent_at if is_clicked else None,
            module_key=module_key,
        )
    )
    db.commit()


def _sold_prospect_mailed_by_two_modules(db: Session) -> User:
    owner = _owner(db)
    prospect = _prospect(db, owner, "Jardins de la Mayenne", "Laval", "FR")
    db.add(
        DemoSite(
            user_id=owner.id,
            prospect_id=prospect.id,
            slug="jardins-de-la-mayenne",
            business_name=prospect.name,
            status=DemoSiteStatus.ACTIVE.value,
            expires_at=naive_utc_now() + timedelta(days=21),
        )
    )
    db.add(Order(user_id=owner.id, prospect_id=prospect.id, status=OrderStatus.PAID.value, amount_cents=50000))
    db.commit()
    _email(db, owner, prospect, WEBSITES_MODULE_KEY, is_clicked=False)
    _email(db, owner, prospect, "site-care", is_clicked=True)
    return owner


def _recap(row: CoverageProspectRow) -> tuple[bool, bool, int, int, int]:
    return (row.has_demo, row.is_sold, row.emails_sent, row.emails_opened, row.emails_clicked)


def test_a_zone_without_module_counts_every_email(db: Session) -> None:
    owner = _sold_prospect_mailed_by_two_modules(db)
    [row] = _zone_rows(db, owner, "FR")
    assert _recap(row) == (True, True, 2, 2, 1)


def test_the_websites_zone_counts_its_own_emails_with_the_demo_and_the_sale(db: Session) -> None:
    owner = _sold_prospect_mailed_by_two_modules(db)
    [row] = _zone_rows(db, owner, "FR", WEBSITES_MODULE_KEY)
    assert _recap(row) == (True, True, 1, 1, 0)


def test_a_product_module_zone_counts_its_own_emails_without_the_demo_or_the_sale(db: Session) -> None:
    owner = _sold_prospect_mailed_by_two_modules(db)
    [row] = _zone_rows(db, owner, "FR", "site-care")
    assert _recap(row) == (False, False, 1, 1, 1)
