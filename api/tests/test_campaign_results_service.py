"""A campaign's results count each prospect once, at the furthest stage the campaign's mails took them.

Visits are human sessions on the prospect's demo inside the campaign's window (after its first
mail, before a later campaign's first mail); replies come from captured mails, the demo banner
and replies added by hand; a paid order makes a sale.
"""

import asyncio
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from models.campaign import Campaign, CampaignStatus
from models.demo_site import DemoSite
from models.demo_site_lead import LEAD_STATUS_SUBMITTED, DemoSiteLead
from models.email_log import EmailLog
from models.email_queue import EmailQueue
from models.email_reply import EmailReply
from models.order import Order
from models.prospect_db import ProspectDB
from schemas.campaign_results import CampaignManualReplyCreate
from services import campaign_results_service as results_module
from services.campaign_results_service import CampaignResultsService
from services.posthog_service import DemoSession

USER_ID = 7
LAUNCH = datetime(2026, 9, 22, 9, 30)


def _prospect(db: Session, name: str, slug: str) -> ProspectDB:
    prospect = ProspectDB(name=name, category="paysagiste", source="google", confidence=2, user_id=USER_ID)
    db.add(prospect)
    db.flush()
    db.add(
        DemoSite(
            user_id=USER_ID,
            prospect_id=prospect.id,
            slug=slug,
            business_name=name,
            status="active",
            expires_at=LAUNCH + timedelta(days=21),
        )
    )
    return prospect


def _send(
    db: Session, campaign: Campaign, prospect: ProspectDB, *, at: datetime, step: int = 0, sent: bool = True
) -> EmailLog | None:
    email_log = None
    if sent:
        email_log = EmailLog(
            user_id=USER_ID,
            prospect_id=prospect.id,
            campaign_id=campaign.id,
            recipient_email=f"{prospect.id}@example.com",
            subject="Le site",
            body_html="<p>Bonjour</p>",
            provider="resend",
            status="delivered",
            sent_at=at,
        )
        db.add(email_log)
        db.flush()
    db.add(
        EmailQueue(
            user_id=USER_ID,
            campaign_id=campaign.id,
            prospect_id=prospect.id,
            queue_type="initial" if step == 0 else "followup",
            follow_up_index=step,
            scheduled_at=at,
            status="sent" if sent else "pending",
            email_log_id=email_log.id if email_log else None,
        )
    )
    return email_log


def _session(
    slug: str,
    started_at: datetime,
    *,
    interactions: int = 6,
    seconds: float | None = 40.0,
    timezone_name: str | None = None,
    language: str | None = None,
) -> DemoSession:
    return DemoSession(
        slug=slug,
        session_id=f"{slug}-{started_at.isoformat()}",
        started_at=started_at,
        device_type="Mobile",
        city="Lausanne",
        interaction_count=interactions,
        time_on_page_seconds=seconds,
        engaged_seconds=20.0,
        timezone_name=timezone_name,
        language=language,
    )


@pytest.fixture
def campaign(db: Session) -> Campaign:
    campaign = Campaign(
        user_id=USER_ID, name="Vague 3 — Suisse", status=CampaignStatus.COMPLETED, channel="email", started_at=LAUNCH
    )
    db.add(campaign)
    db.flush()
    return campaign


@pytest.fixture
def fake_sessions(monkeypatch: pytest.MonkeyPatch) -> list[DemoSession]:
    sessions: list[DemoSession] = []

    async def get_demo_sessions(slugs: list[str], since: datetime) -> list[DemoSession]:
        return [session for session in sessions if session.slug in slugs and session.started_at >= since]

    monkeypatch.setattr(results_module.posthog_service, "get_demo_sessions", get_demo_sessions)
    return sessions


@pytest.mark.asyncio
async def test_a_link_scanner_is_not_a_visit_while_prospects_everywhere_are(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    """The scanner ran Perrier Élec's demo 24 s after him, on an American clock in English: only he visited."""
    perrier = _prospect(db, "Perrier Élec", "perrierelec")
    caribbean = _prospect(db, "Élec Caraïbes", "elec-caraibes")
    caribbean.address = "Rue Victor Hugo, 97200 Fort-de-France"
    swiss = _prospect(db, "Jardins Dos Santos", "jardins-dos-santos")
    swiss.country = "CH"
    campaign.prospects = [perrier, caribbean, swiss]
    db.flush()
    for prospect in (perrier, caribbean, swiss):
        _send(db, campaign, prospect, at=LAUNCH)
    db.commit()
    opened = LAUNCH + timedelta(hours=5)
    fake_sessions.extend(
        [
            _session("perrierelec", opened, timezone_name="Europe/Paris", language="fr"),
            _session(
                "perrierelec",
                opened + timedelta(seconds=24),
                seconds=25.0,
                timezone_name="America/Los_Angeles",
                language="en-US",
            ),
            _session("elec-caraibes", opened, timezone_name="America/Martinique", language="fr-FR"),
            _session("jardins-dos-santos", opened, timezone_name="Europe/Zurich", language="pt-PT"),
        ]
    )

    results = await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert results is not None
    visits = {prospect.name: [visit.active_seconds for visit in prospect.visits] for prospect in results.prospects}
    assert visits == {"Perrier Élec": [40], "Élec Caraïbes": [40], "Jardins Dos Santos": [40]}
    assert results.totals.visited == 3


@pytest.mark.asyncio
async def test_each_prospect_lands_on_the_furthest_stage_its_mails_took_it(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    buyer = _prospect(db, "Garage Nomade", "garage-nomade")
    interested = _prospect(db, "Les projets d'Hugo", "les-projets-d-hugo")
    refuser = _prospect(db, "AK Paysagiste", "ak-paysagiste")
    banner = _prospect(db, "TP Motorsport", "tp-motorsport")
    visitor = _prospect(db, "Jardin du Monde", "jardin-du-monde")
    silent = _prospect(db, "Jardins A. Haziri", "jardins-a-haziri")
    waiting = _prospect(db, "Newtech", "newtech")
    campaign.prospects = [buyer, interested, refuser, banner, visitor, silent, waiting]
    db.flush()
    logs = {p.id: _send(db, campaign, p, at=LAUNCH) for p in (buyer, interested, refuser, banner, visitor, silent)}
    _send(db, campaign, banner, at=LAUNCH + timedelta(days=3), step=1)
    _send(db, campaign, waiting, at=LAUNCH + timedelta(days=6), sent=False)
    for prospect, intent in ((interested, "interested"), (refuser, "not_interested")):
        db.add(
            EmailReply(
                email_log_id=logs[prospect.id].id,
                user_id=USER_ID,
                prospect_id=prospect.id,
                from_email="p@example.com",
                body_text="Ça peut être intéressant\n\nLe lun. a écrit :\n> Bonjour",
                resend_email_id=f"r-{prospect.id}",
                matched_by="token",
                is_auto_reply=False,
                received_at=LAUNCH + timedelta(hours=2),
                intent=intent,
            )
        )
    banner_site = db.query(DemoSite).filter(DemoSite.prospect_id == banner.id).one()
    db.add(
        DemoSiteLead(
            user_id=USER_ID,
            prospect_id=banner.id,
            demo_site_id=banner_site.id,
            message="Ça pourrait intéresser",
            status=LEAD_STATUS_SUBMITTED,
            created_at=LAUNCH + timedelta(days=4),
        )
    )
    db.add(
        Order(
            user_id=USER_ID, prospect_id=buyer.id, status="paid", amount_cents=50000, paid_at=LAUNCH + timedelta(days=5)
        )
    )
    db.commit()
    fake_sessions.extend(
        [
            _session("jardin-du-monde", LAUNCH - timedelta(days=1)),
            _session("jardin-du-monde", LAUNCH + timedelta(minutes=6)),
            _session("jardin-du-monde", LAUNCH + timedelta(minutes=47), seconds=None),
            _session("garage-nomade", LAUNCH + timedelta(minutes=28)),
        ]
    )

    results = await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert results is not None
    states = {prospect.name: prospect.state for prospect in results.prospects}
    assert states == {
        "Garage Nomade": "sold",
        "Les projets d'Hugo": "interested",
        "AK Paysagiste": "refused",
        "TP Motorsport": "interested",
        "Jardin du Monde": "visited",
        "Jardins A. Haziri": "silent",
        "Newtech": "pending",
    }
    visitor_visits = next(p for p in results.prospects if p.name == "Jardin du Monde").visits
    assert [visit.active_seconds for visit in visitor_visits] == [40, 20]
    totals = results.totals
    assert (totals.contacted, totals.visited, totals.replied, totals.interested, totals.refused, totals.sales) == (
        6,
        2,
        3,
        3,
        1,
        1,
    )
    assert (totals.first_mails_sent, totals.follow_ups_sent, totals.planned_first_mails) == (6, 1, 1)
    banner_reply = next(reply for reply in results.replies if reply.channel == "banner")
    assert banner_reply.answered_step == 1
    email_reply = next(reply for reply in results.replies if reply.prospect_id == interested.id)
    assert email_reply.excerpt == "Ça peut être intéressant"
    assert results.next_send is not None and results.next_send.prospect_name == "Newtech"
    assert results.demo_sites.online == 7


@pytest.mark.asyncio
async def test_a_later_campaign_keeps_its_own_visits(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    prospect = _prospect(db, "Barbershop63", "barbershop63")
    campaign.prospects = [prospect]
    reminder = Campaign(
        user_id=USER_ID, name="Dernier rappel", status=CampaignStatus.COMPLETED, channel="email", started_at=LAUNCH
    )
    db.add(reminder)
    db.flush()
    reminder.prospects = [prospect]
    _send(db, campaign, prospect, at=LAUNCH)
    _send(db, reminder, prospect, at=LAUNCH + timedelta(days=10))
    db.commit()
    fake_sessions.extend(
        [
            _session("barbershop63", LAUNCH + timedelta(hours=1)),
            _session("barbershop63", LAUNCH + timedelta(days=10, hours=1)),
        ]
    )

    first = await CampaignResultsService().build(db, USER_ID, campaign.id)
    later = await CampaignResultsService().build(db, USER_ID, reminder.id)

    assert first is not None and later is not None
    assert len(first.prospects[0].visits) == 1
    assert len(later.prospects[0].visits) == 1


@pytest.mark.asyncio
async def test_each_prospect_comes_with_its_numbers_and_country_for_the_search(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    """The results' search finds a prospect by any of its numbers, read in its own country."""
    with_two_numbers = _prospect(db, "Garage du Lac", "garage-du-lac")
    with_two_numbers.country = "CH"
    with_two_numbers.phones = ["+41 26 652 11 11", "079 123 45 67"]
    with_two_numbers.phone = "+41 26 652 11 11"
    with_one_number = _prospect(db, "Jardins des Tilleuls", "jardins-des-tilleuls")
    with_one_number.phone = "06 12 34 56 78"
    campaign.prospects = [with_two_numbers, with_one_number]
    _send(db, campaign, with_two_numbers, at=LAUNCH)
    _send(db, campaign, with_one_number, at=LAUNCH)
    db.commit()

    results = await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert results is not None
    by_name = {prospect.name: prospect for prospect in results.prospects}
    assert (by_name["Garage du Lac"].country, by_name["Garage du Lac"].phones) == (
        "CH",
        ["+41 26 652 11 11", "079 123 45 67"],
    )
    assert (by_name["Jardins des Tilleuls"].country, by_name["Jardins des Tilleuls"].phones) == (
        "FR",
        ["06 12 34 56 78"],
    )


@pytest.mark.asyncio
async def test_a_reply_added_by_hand_counts_and_marks_the_mail_replied(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    prospect = _prospect(db, "AK Paysagiste", "ak-paysagiste")
    campaign.prospects = [prospect]
    _send(db, campaign, prospect, at=LAUNCH)
    follow_up_log = _send(db, campaign, prospect, at=LAUNCH + timedelta(days=5), step=1)
    db.commit()
    service = CampaignResultsService()
    assert (await service.build(db, USER_ID, campaign.id)).totals.replied == 0

    reply = service.add_manual_reply(
        db,
        USER_ID,
        campaign.id,
        CampaignManualReplyCreate(prospect_id=prospect.id, verdict="refused", message="Retirez mon site."),
    )

    assert (reply.channel, reply.answered_step, reply.is_handled) == ("manual", 1, True)
    assert follow_up_log is not None and follow_up_log.replied_at is not None
    results = await service.build(db, USER_ID, campaign.id)
    assert results is not None
    assert results.prospects[0].state == "refused"
    assert results.replies[0].excerpt == "Retirez mon site."


@pytest.mark.asyncio
async def test_benchmarks_skip_campaigns_that_never_sent(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    prospect = _prospect(db, "Schoch Electricité", "schoch-electricite")
    campaign.prospects = [prospect]
    draft_like = Campaign(
        user_id=USER_ID, name="Pas partie", status=CampaignStatus.ACTIVE, channel="email", started_at=LAUNCH
    )
    db.add(draft_like)
    _send(db, campaign, prospect, at=LAUNCH)
    db.commit()
    fake_sessions.append(_session("schoch-electricite", LAUNCH + timedelta(minutes=25)))

    benchmarks = await CampaignResultsService().build_benchmarks(db, USER_ID)

    assert [(b.name, b.contacted, b.visited) for b in benchmarks.campaigns] == [("Vague 3 — Suisse", 1, 1)]


@pytest.mark.asyncio
async def test_demo_expiry_range_skips_sites_whose_countdown_has_not_started(
    db: Session, campaign: Campaign, fake_sessions: list[DemoSession]
) -> None:
    reached = _prospect(db, "Garage Nomade", "garage-nomade")
    waiting = _prospect(db, "Newtech", "newtech")
    campaign.prospects = [reached, waiting]
    db.flush()
    db.query(DemoSite).filter(DemoSite.prospect_id == reached.id).one().demo_link_sent_at = LAUNCH
    db.query(DemoSite).filter(DemoSite.prospect_id == waiting.id).one().expires_at = datetime(2099, 12, 31, 23, 59, 59)
    _send(db, campaign, reached, at=LAUNCH)
    db.commit()

    results = await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert results is not None
    assert results.demo_sites.online == 2
    assert results.demo_sites.first_expiry_at == LAUNCH + timedelta(days=21)
    assert results.demo_sites.last_expiry_at == LAUNCH + timedelta(days=21)


@pytest.mark.asyncio
async def test_posthog_is_asked_once_the_database_connection_is_handed_back(
    db: Session, campaign: Campaign, monkeypatch: pytest.MonkeyPatch
) -> None:
    prospect = _prospect(db, "Garage Nomade", "garage-nomade")
    campaign.prospects = [prospect]
    _send(db, campaign, prospect, at=LAUNCH)
    db.commit()
    transaction_open_during_posthog: list[bool] = []

    async def get_demo_sessions(slugs: list[str], since: datetime) -> list[DemoSession]:
        transaction_open_during_posthog.append(db.in_transaction())
        return []

    monkeypatch.setattr(results_module.posthog_service, "get_demo_sessions", get_demo_sessions)

    await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert transaction_open_during_posthog == [False]


@pytest.mark.asyncio
@pytest.mark.parametrize(("sessions", "is_available"), [(None, False), ([], True)])
async def test_visit_tracking_is_unavailable_when_posthog_could_not_be_read(
    db: Session,
    campaign: Campaign,
    monkeypatch: pytest.MonkeyPatch,
    sessions: list[DemoSession] | None,
    is_available: bool,
) -> None:
    prospect = _prospect(db, "Garage Nomade", "garage-nomade")
    campaign.prospects = [prospect]
    _send(db, campaign, prospect, at=LAUNCH)
    db.commit()
    monkeypatch.setattr(results_module.posthog_service, "_project_id", "42")
    monkeypatch.setattr(results_module.posthog_service, "_api_key", "phx_test")

    async def get_demo_sessions(slugs: list[str], since: datetime) -> list[DemoSession] | None:
        return sessions

    monkeypatch.setattr(results_module.posthog_service, "get_demo_sessions", get_demo_sessions)

    results = await CampaignResultsService().build(db, USER_ID, campaign.id)

    assert results is not None
    assert results.is_visit_tracking_available is is_available
    assert results.totals.visited == 0


@pytest.mark.asyncio
async def test_benchmarks_survive_an_unreadable_posthog(
    db: Session, campaign: Campaign, monkeypatch: pytest.MonkeyPatch
) -> None:
    prospect = _prospect(db, "Garage Nomade", "garage-nomade")
    campaign.prospects = [prospect]
    _send(db, campaign, prospect, at=LAUNCH)
    db.commit()

    async def get_demo_sessions(slugs: list[str], since: datetime) -> list[DemoSession] | None:
        return None

    monkeypatch.setattr(results_module.posthog_service, "get_demo_sessions", get_demo_sessions)

    benchmarks = await CampaignResultsService().build_benchmarks(db, USER_ID)

    assert [(benchmark.campaign_id, benchmark.contacted, benchmark.visited) for benchmark in benchmarks.campaigns] == [
        (campaign.id, 1, 0)
    ]


@pytest.mark.asyncio
async def test_concurrent_requests_share_one_computation(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    service = CampaignResultsService()
    readings: list[int] = []

    def read_benchmarks(_: Session, user_id: int) -> results_module._DatabaseReading:
        readings.append(user_id)
        return results_module._DatabaseReading(campaigns=[], prospect_ids_by_slug={})

    monkeypatch.setattr(service, "_read_benchmarks", read_benchmarks)
    monkeypatch.setattr(CampaignResultsService, "_release_connection", staticmethod(lambda _: None))

    first, second = await asyncio.gather(service.build_benchmarks(db, USER_ID), service.build_benchmarks(db, USER_ID))

    assert readings == [USER_ID]
    assert first is second
