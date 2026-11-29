"""Each product module sees its own campaigns: their list, their sends of the week, their forecast, their names."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import services.campaign_service as campaign_service_module
from api.v1.routes.campaigns import router as campaigns_router
from core.clock import naive_utc_now
from core.database import get_db
from core.product_modules.campaign_offer import CampaignOffer
from core.product_modules.contract import WEBSITES_MODULE_KEY, ProductModule
from core.product_modules.registry import product_module_registry
from enums.sms_template_category import SmsTemplateCategory
from migrations.add_campaign_created_from_module_key import run_migration
from models.campaign import Campaign, CampaignStatus
from models.email_log import EmailLog
from models.email_queue import EmailQueue
from models.email_template import EmailTemplate
from models.prospect_db import ProspectDB
from models.sms_auto_queue import SmsAutoQueue
from services import campaign_results_service as results_module
from services.auth_service import get_current_user
from services.posthog_service import DemoSession
from services.sms.templates import SmsTemplate
from services.sms_auto_campaign_service import SMS_AUTO_RELANCE_KIND

_USER_ID = 7
_MODULE_KEY = "ai-assistant"

_RECEPTIONIST_SMS = SmsTemplate(
    key="receptionniste-premier-contact-test",
    name="Réceptionniste - premier contact",
    category=SmsTemplateCategory.FIRST_CONTACT,
    body="{salutation}, votre réceptionniste répond déjà : {lien_receptionniste_test} {signature}",
)


class _ReceptionistOffer(CampaignOffer):
    """A receptionist sold by email and by SMS, linked by ``{lien_receptionniste_test}``."""

    module_key: ClassVar[str] = _MODULE_KEY
    offer_label: ClassVar[str] = "receptionist"
    expired_offer_skip_reason: ClassVar[str] = "Réceptionniste expirée"
    email_link_variables: ClassVar[tuple[str, ...]] = ("lien_receptionniste_test",)
    email_offer_variables: ClassVar[tuple[str, ...]] = ("lien_receptionniste_test",)
    sms_link_variables: ClassVar[tuple[str, ...]] = ("lien_receptionniste_test",)
    sms_offer_variables: ClassVar[tuple[str, ...]] = ("lien_receptionniste_test",)
    missing_offer_skip_reason: ClassVar[str] = "Pas de réceptionniste"
    missing_offer_launch_summary: ClassVar[str] = "faute de réceptionniste"

    def sms_templates(self) -> list[SmsTemplate]:
        """The receptionist's first-contact SMS."""
        return [_RECEPTIONIST_SMS]


class _ReceptionistModule(ProductModule):
    key: ClassVar[str] = _MODULE_KEY
    label: ClassVar[str] = "Réceptionniste IA"
    enabled_by_default: ClassVar[bool] = True

    def campaign_offer(self) -> CampaignOffer:
        """The receptionist."""
        return _ReceptionistOffer()


@dataclass(frozen=True)
class _UserCampaigns:
    """The user's campaigns of both modules, each sending one with a send pending this week."""

    websites: Campaign
    receptionist: Campaign
    receptionist_by_sms: Campaign
    receptionist_draft: Campaign
    relance_j30: Campaign


@pytest.fixture
def receptionist_installed() -> Iterator[None]:
    product_module_registry.use([_ReceptionistModule()])
    yield


def _template(db: Session, name: str, body_html: str) -> EmailTemplate:
    template = EmailTemplate(user_id=_USER_ID, name=name, subject=name, body_html=body_html)
    db.add(template)
    db.flush()
    return template


def _campaign(db: Session, name: str, **columns: Any) -> Campaign:
    campaign = Campaign(user_id=_USER_ID, name=name, **columns)
    db.add(campaign)
    db.flush()
    return campaign


def _prospect(db: Session, campaign: Campaign, name: str) -> ProspectDB:
    prospect = ProspectDB(
        name=name,
        email=f"{name.lower().replace(' ', '-')}@example.com",
        category="garage",
        source="google",
        confidence=2,
        user_id=_USER_ID,
    )
    db.add(prospect)
    db.flush()
    campaign.prospects.append(prospect)
    return prospect


def _pending_send(db: Session, campaign: Campaign, prospect: ProspectDB, *, at: datetime) -> None:
    db.add(
        EmailQueue(
            user_id=_USER_ID,
            campaign_id=campaign.id,
            prospect_id=prospect.id,
            queue_type="initial",
            follow_up_index=0,
            scheduled_at=at,
            status="pending",
        )
    )


@pytest.fixture
def campaigns(db: Session, receptionist_installed: None) -> _UserCampaigns:
    in_two_days: datetime = naive_utc_now() + timedelta(days=2)
    websites_template = _template(db, "Votre site", "<p>Votre site : {lien_demo}</p>")
    receptionist_template = _template(db, "Votre réceptionniste", "<p>Elle répond : {lien_receptionniste_test}</p>")
    websites = _campaign(
        db, "Vague 5 — Paysagistes", status=CampaignStatus.ACTIVE, channel="email", template_id=websites_template.id
    )
    receptionist = _campaign(
        db,
        "Réceptionniste — Garages",
        status=CampaignStatus.ACTIVE,
        channel="email",
        template_id=receptionist_template.id,
    )
    receptionist_by_sms = _campaign(
        db, "Réceptionniste — SMS", status=CampaignStatus.DRAFT, channel="sms", sms_template_key=_RECEPTIONIST_SMS.key
    )
    receptionist_draft = _campaign(
        db,
        "Réceptionniste — Plombiers",
        status=CampaignStatus.DRAFT,
        channel="email",
        created_from_module_key=_MODULE_KEY,
    )
    relance_j30 = _campaign(
        db, "Relances SMS J+30", status=CampaignStatus.ACTIVE, channel="sms", system_kind=SMS_AUTO_RELANCE_KIND
    )
    jardins_morel = _prospect(db, websites, "Jardins Morel")
    garage_lefort = _prospect(db, receptionist, "Garage Lefort")
    relanced = _prospect(db, relance_j30, "Paysages Durand")
    _pending_send(db, websites, jardins_morel, at=in_two_days)
    _pending_send(db, receptionist, garage_lefort, at=in_two_days)
    db.add_all(
        [
            SmsAutoQueue(
                user_id=_USER_ID,
                prospect_id=relanced.id,
                campaign_id=relance_j30.id,
                kind="relance",
                status="pending",
                scheduled_at=in_two_days,
            ),
            SmsAutoQueue(
                user_id=_USER_ID,
                prospect_id=jardins_morel.id,
                kind="cold",
                status="pending",
                scheduled_at=in_two_days + timedelta(days=1),
            ),
        ]
    )
    db.commit()
    return _UserCampaigns(
        websites=websites,
        receptionist=receptionist,
        receptionist_by_sms=receptionist_by_sms,
        receptionist_draft=receptionist_draft,
        relance_j30=relance_j30,
    )


def _client(db: Session) -> TestClient:
    """The campaign routes, called by the signed-in user on the test database."""
    application = FastAPI()
    application.include_router(campaigns_router)
    signed_in_user: Any = SimpleNamespace(id=_USER_ID)
    application.dependency_overrides[get_current_user] = lambda: signed_in_user
    application.dependency_overrides[get_db] = lambda: db
    return TestClient(application)


def _listing(db: Session, module_key: str | None = None) -> dict[str, Any]:
    params: dict[str, str] = {} if module_key is None else {"module_key": module_key}
    response = _client(db).get("/campaigns", params=params)
    assert response.status_code == 200
    return response.json()


def _listed_names(db: Session, module_key: str | None = None) -> set[str]:
    return {campaign["name"] for campaign in _listing(db, module_key)["campaigns"]}


def _forecast(db: Session, module_key: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, str] = {} if module_key is None else {"module_key": module_key}
    response = _client(db).get("/campaigns/forecast", params=params)
    assert response.status_code == 200
    return response.json()["items"]


def test_a_module_lists_its_own_campaigns_and_their_sends_of_the_week(db: Session, campaigns: _UserCampaigns) -> None:
    listing = _listing(db, _MODULE_KEY)

    assert {campaign["name"] for campaign in listing["campaigns"]} == {
        "Réceptionniste — Garages",
        "Réceptionniste — SMS",
        "Réceptionniste — Plombiers",
    }
    assert {campaign["module_key"] for campaign in listing["campaigns"]} == {_MODULE_KEY}
    assert (listing["total"], listing["upcoming_sends_7d"]) == (3, 1)


def test_the_websites_module_lists_its_campaigns_with_the_j30_relance(db: Session, campaigns: _UserCampaigns) -> None:
    listing = _listing(db, WEBSITES_MODULE_KEY)

    assert {campaign["name"] for campaign in listing["campaigns"]} == {"Vague 5 — Paysagistes", "Relances SMS J+30"}
    assert (listing["total"], listing["upcoming_sends_7d"]) == (2, 1)


def test_without_a_module_the_list_shows_every_campaign(db: Session, campaigns: _UserCampaigns) -> None:
    listing = _listing(db)

    assert {campaign["name"]: campaign["module_key"] for campaign in listing["campaigns"]} == {
        "Vague 5 — Paysagistes": WEBSITES_MODULE_KEY,
        "Relances SMS J+30": WEBSITES_MODULE_KEY,
        "Réceptionniste — Garages": _MODULE_KEY,
        "Réceptionniste — SMS": _MODULE_KEY,
        "Réceptionniste — Plombiers": _MODULE_KEY,
    }
    assert (listing["total"], listing["upcoming_sends_7d"]) == (5, 2)


def test_a_module_forecasts_its_own_sends_and_the_websites_module_the_automated_sms(
    db: Session, campaigns: _UserCampaigns
) -> None:
    receptionist_week = _forecast(db, _MODULE_KEY)
    websites_week = _forecast(db, WEBSITES_MODULE_KEY)
    whole_week = _forecast(db)

    assert [(item["campaign_name"], item["queue_type"]) for item in receptionist_week] == [
        ("Réceptionniste — Garages", "initial")
    ]
    assert [(item["campaign_name"], item["queue_type"]) for item in websites_week] == [
        ("Vague 5 — Paysagistes", "initial"),
        ("Relances SMS J+30", "sms_relance"),
        ("Cold SMS auto", "sms_cold"),
    ]
    assert len(whole_week) == 4


def _create(db: Session, name: str, module_key: str) -> dict[str, Any]:
    # SQLite keeps the status as written and reads it back by the enum's name: the lowercase default only reads on MySQL.
    response = _client(db).post("/campaigns", json={"name": name, "module_key": module_key, "status": "DRAFT"})
    assert response.status_code == 201
    return response.json()


def test_a_campaign_created_in_a_module_stays_there_until_its_messages_file_it_elsewhere(
    db: Session, campaigns: _UserCampaigns, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(campaign_service_module.activity_log_service, "record", lambda **_entry: None)

    created = _create(db, "Réceptionniste — Électriciens", _MODULE_KEY)

    assert created["module_key"] == _MODULE_KEY
    assert "Réceptionniste — Électriciens" in _listed_names(db, _MODULE_KEY)
    assert "Réceptionniste — Électriciens" not in _listed_names(db, WEBSITES_MODULE_KEY)

    _client(db).patch(f"/campaigns/{created['id']}/settings", json={"template_id": campaigns.websites.template_id})

    assert "Réceptionniste — Électriciens" in _listed_names(db, WEBSITES_MODULE_KEY)
    assert "Réceptionniste — Électriciens" not in _listed_names(db, _MODULE_KEY)


def test_a_campaign_created_from_an_unknown_module_belongs_to_websites(
    db: Session, campaigns: _UserCampaigns, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(campaign_service_module.activity_log_service, "record", lambda **_entry: None)

    created = _create(db, "Essai", "module-inconnu")

    assert created["module_key"] == WEBSITES_MODULE_KEY
    assert "Essai" in _listed_names(db, WEBSITES_MODULE_KEY)


def test_the_add_prospects_picker_names_the_module_campaigns_only(db: Session, campaigns: _UserCampaigns) -> None:
    jardins_morel: ProspectDB = campaigns.websites.prospects[0]
    campaigns.receptionist.prospects.append(jardins_morel)
    db.commit()

    response = _client(db).get("/campaigns/prospect-memberships", params={"module_key": _MODULE_KEY})

    assert response.json()["memberships"][str(jardins_morel.id)] == [
        {"id": campaigns.receptionist.id, "name": "Réceptionniste — Garages"}
    ]


def test_a_campaign_is_compared_with_the_campaigns_of_its_module_only(
    db: Session, campaigns: _UserCampaigns, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_visit(slugs: list[str], since: datetime) -> list[DemoSession]:
        return []

    monkeypatch.setattr(results_module.posthog_service, "get_demo_sessions", no_visit)
    monkeypatch.setattr(results_module.campaign_results_service, "_benchmarks_cache", {})
    sent_at: datetime = naive_utc_now() - timedelta(days=3)
    for campaign in (campaigns.websites, campaigns.receptionist):
        campaign.started_at = sent_at
        prospect: ProspectDB = campaign.prospects[0]
        email_log = EmailLog(
            user_id=_USER_ID,
            prospect_id=prospect.id,
            campaign_id=campaign.id,
            recipient_email=prospect.email,
            subject="Bonjour",
            body_html="<p>Bonjour</p>",
            provider="resend",
            status="delivered",
            sent_at=sent_at,
        )
        db.add(email_log)
        db.flush()
        db.add(
            EmailQueue(
                user_id=_USER_ID,
                campaign_id=campaign.id,
                prospect_id=prospect.id,
                queue_type="initial",
                follow_up_index=0,
                scheduled_at=sent_at,
                status="sent",
                email_log_id=email_log.id,
            )
        )
    db.commit()
    client = _client(db)

    receptionist_benchmarks = client.get("/campaigns/results/benchmarks", params={"module_key": _MODULE_KEY}).json()
    every_benchmark = client.get("/campaigns/results/benchmarks").json()

    assert [benchmark["name"] for benchmark in receptionist_benchmarks["campaigns"]] == ["Réceptionniste — Garages"]
    assert len(every_benchmark["campaigns"]) == 2


def test_the_migration_files_each_campaign_under_the_module_its_messages_sell(
    db: Session, engine: Engine, campaigns: _UserCampaigns
) -> None:
    campaigns.receptionist.created_from_module_key = WEBSITES_MODULE_KEY
    campaigns.receptionist_by_sms.created_from_module_key = WEBSITES_MODULE_KEY
    db.commit()

    run_migration(engine)
    db.expire_all()

    assert campaigns.receptionist.created_from_module_key == _MODULE_KEY
    assert campaigns.receptionist_by_sms.created_from_module_key == _MODULE_KEY
    assert campaigns.receptionist_draft.created_from_module_key == _MODULE_KEY
    assert campaigns.websites.created_from_module_key == WEBSITES_MODULE_KEY
    assert campaigns.relance_j30.created_from_module_key == WEBSITES_MODULE_KEY
