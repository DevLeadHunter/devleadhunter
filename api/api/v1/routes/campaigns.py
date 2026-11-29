"""
Campaign routes for API v1.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from core.database import get_db
from models.campaign import Campaign, CampaignStatus
from models.campaign_follow_up import CampaignFollowUp
from models.email_queue import EmailQueue
from models.prospect_db import ProspectDB
from models.sms_auto_queue import SmsAutoQueue
from models.user import User
from schemas.campaign import (
    CampaignCreate,
    CampaignDetailResponse,
    CampaignEnqueueOutcome,
    CampaignFollowUpCreate,
    CampaignFollowUpResponse,
    CampaignFollowUpUpdate,
    CampaignForecastResponse,
    CampaignListResponse,
    CampaignOfferSkip,
    CampaignProspectAdd,
    CampaignProspectReorder,
    CampaignProspectResponse,
    CampaignResponse,
    CampaignScheduledLaunchRequest,
    CampaignSettingsUpdate,
    CampaignSkippedProspect,
    CampaignStats,
    CampaignUpdate,
)
from schemas.campaign_results import (
    CampaignBenchmarksResponse,
    CampaignManualReplyCreate,
    CampaignResultsReply,
    CampaignResultsResponse,
)
from schemas.campaign_storyblok_spaces import CampaignStoryblokSpacesResponse
from schemas.campaign_videos import CampaignVideoRequestsCreate, CampaignVideoRequestsResponse, CampaignVideosResponse
from services.auth_service import get_current_user
from services.campaign_follow_up_rules import CampaignFollowUpRules
from services.campaign_launch_service import CampaignLaunchOverrides, campaign_launch_service
from services.campaign_module_service import campaign_module_service
from services.campaign_queue_service import CampaignQueueService, EnqueueResult
from services.campaign_results_service import campaign_results_service
from services.campaign_scheduled_launch_service import (
    CampaignLaunchUnderwayError,
    CampaignScheduledLaunchError,
    campaign_scheduled_launch_service,
)
from services.campaign_service import campaign_service
from services.campaign_storyblok_spaces_service import CampaignStoryblokSpacesService
from services.campaign_videos_service import CampaignVideosService
from services.sms.send_window import france_send_window
from services.sms.templates import find_sms_template
from services.sms_auto_campaign_service import SMS_AUTO_RELANCE_KIND

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


class LaunchCampaignRequest(BaseModel):
    """Payload for POST /campaigns/{id}/launch."""

    template_id: int | None = None
    ab_template_id_b: int | None = None
    follow_up_template_id: int | None = None
    follow_up_delay_days: int = 5
    send_delay_minutes: int = 20


class SendNowRequest(BaseModel):
    """Payload for POST /campaigns/{id}/send-now."""

    prospect_id: int
    template_id: int


def _parse_forecast_start(start: str | None) -> datetime:
    """Parse the forecast window start into a naive-UTC datetime.

    Accepts an ISO datetime (zoned or not); a zoned value is converted to UTC. Defaults to
    today 00:00 UTC when omitted.

    Args:
        start: ISO datetime string, or None.

    Returns:
        The window start as a naive-UTC datetime.

    Raises:
        HTTPException: 422 when ``start`` is not a valid ISO datetime.
    """
    if not start:
        return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    try:
        parsed: datetime = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid start datetime") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def _ab_variants_by_prospect(db: Session, campaign_id: int) -> dict[int, str | None]:
    """Map each prospect to the A/B variant assigned on its initial queue item."""
    rows = db.execute(
        select(EmailQueue.prospect_id, EmailQueue.ab_variant).where(
            EmailQueue.campaign_id == campaign_id,
            EmailQueue.queue_type == "initial",
        )
    ).all()
    return dict(rows)


def _detail_response(
    db: Session, campaign, enqueue_outcome: CampaignEnqueueOutcome | None = None
) -> CampaignDetailResponse:
    """Build a CampaignDetailResponse from a Campaign ORM object (``enqueue_outcome`` only after an add)."""
    ab_variants = _ab_variants_by_prospect(db, campaign.id)
    return CampaignDetailResponse(
        id=campaign.id,
        user_id=campaign.user_id,
        name=campaign.name,
        description=campaign.description,
        status=campaign.status,
        channel=campaign.channel,
        sms_template_key=campaign.sms_template_key,
        system_kind=campaign.system_kind,
        module_key=campaign_module_service.resolve_module_key(db, campaign),
        template_id=campaign.template_id,
        ab_template_id_b=campaign.ab_template_id_b,
        send_delay_minutes=campaign.send_delay_minutes,
        follow_up_delay_days=campaign.follow_up_delay_days,
        behavior_personalized_followups=campaign.behavior_personalized_followups,
        include_video=campaign.include_video,
        max_emails_per_day=campaign.max_emails_per_day,
        started_at=campaign.started_at,
        scheduled_launch_at=campaign.scheduled_launch_at,
        scheduled_launch_error=campaign.scheduled_launch_error,
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        prospects_count=len(campaign.prospects),
        supports_ready_backfill=CampaignQueueService(db).supports_ready_backfill(campaign),
        enqueue_outcome=enqueue_outcome,
        prospects=[
            CampaignProspectResponse(
                id=prospect.id,
                name=prospect.name,
                email=prospect.email,
                phone=prospect.phone,
                city=prospect.city,
                category=prospect.category,
                source=prospect.source,
                confidence=prospect.confidence,
                ab_variant=ab_variants.get(prospect.id),
            )
            for prospect in campaign.prospects
        ],
        follow_ups=[_follow_up_response(fu) for fu in sorted(campaign.follow_ups, key=lambda x: x.position)],
    )


def _follow_up_response(follow_up: CampaignFollowUp) -> CampaignFollowUpResponse:
    """Serialize a follow-up step with the name of its email or SMS template."""
    sms_template = find_sms_template(follow_up.sms_template_key) if follow_up.sms_template_key else None
    return CampaignFollowUpResponse(
        id=follow_up.id,
        campaign_id=follow_up.campaign_id,
        template_id=follow_up.template_id,
        template_name=follow_up.template.name if follow_up.template else None,
        template_subject=follow_up.template.subject if follow_up.template else None,
        sms_template_key=follow_up.sms_template_key,
        sms_template_name=sms_template.name if sms_template else None,
        delay_days=follow_up.delay_days,
        position=follow_up.position,
        created_at=follow_up.created_at,
    )


def _saved_steps(campaign: Campaign) -> list[CampaignFollowUpCreate]:
    """The campaign's saved follow-up sequence, in order, as the follow-up rules read it."""
    return [
        CampaignFollowUpCreate(
            template_id=follow_up.template_id,
            sms_template_key=follow_up.sms_template_key,
            delay_days=follow_up.delay_days,
            position=follow_up.position,
        )
        for follow_up in sorted(campaign.follow_ups, key=lambda step: step.position)
    ]


def _refuse_invalid_follow_ups(
    campaign: Campaign, steps: list[CampaignFollowUpCreate], *, first_contact_key: str | None
) -> None:
    """Refuse a follow-up sequence the campaign's channel cannot send.

    Raises:
        HTTPException: 422 with the reason shown to the user.
    """
    refusal = CampaignFollowUpRules.refusal(campaign, steps, first_contact_key=first_contact_key)
    if refusal:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=refusal)


def _get_or_404(db: Session, campaign_id: int, user_id: int):
    """Fetch campaign or raise 404."""
    campaign = campaign_service.get_campaign(db, campaign_id, user_id)
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return campaign


def _is_system_auto_relance(campaign) -> bool:
    """Whether *campaign* is the product-managed « Relances SMS J+30 » campaign."""
    return campaign.system_kind == SMS_AUTO_RELANCE_KIND


def _refuse_system_management() -> None:
    """Refuse an operator mutation on a system campaign — it feeds and manages itself.

    Raises:
        HTTPException: Always, with a 409 explaining where the campaign is piloted.
    """
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Campagne gérée automatiquement — pilotez ses envois depuis le prévisionnel "
            "et son automatisation dans Paramètres → Relance SMS."
        ),
    )


def _drop_scheduled_launch(db: Session, campaign: Campaign) -> None:
    """Drop the campaign's scheduled launch: cancelled by its owner, or replaced by a start by hand the loop must not repeat.

    Raises:
        HTTPException: 409 while the launch loop is starting the campaign.
    """
    try:
        campaign_scheduled_launch_service.cancel(db, campaign)
    except CampaignLaunchUnderwayError as underway:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(underway)) from underway


def _offer_skips(result: EnqueueResult) -> list[CampaignOfferSkip]:
    """The prospects each product module's offer left out of the queue, with the module's name."""
    from core.product_modules.registry import product_module_registry

    skips: list[CampaignOfferSkip] = []
    for module_key, entries in result.skipped_without_offer.items():
        module = product_module_registry.get(module_key)
        skips.append(
            CampaignOfferSkip(
                module_key=module_key,
                module_label=module.label if module is not None else module_key,
                prospects=[CampaignSkippedProspect(id=int(entry["id"]), name=str(entry["name"])) for entry in entries],
            )
        )
    return skips


@router.post("", response_model=CampaignDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    campaign_data: CampaignCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new email campaign."""
    campaign = campaign_service.create_campaign(db, current_user.id, campaign_data)
    return _detail_response(db, campaign)


@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    status: str | None = Query(None),
    module_key: str | None = Query(None, description="Keep the campaigns of this module"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List the current user's campaigns, those of one module when it is named, with their pending sends of the week."""
    module_campaign_ids: set[int] | None = campaign_module_service.build_campaign_id_filter(
        db, current_user.id, module_key
    )
    campaigns, total = campaign_service.list_campaigns(
        db, current_user.id, skip, limit, status, campaign_ids=module_campaign_ids
    )
    module_keys: dict[int, str] = campaign_module_service.resolve_module_keys(db, campaigns)
    queue_service = CampaignQueueService(db)
    next_send_at_by_campaign = queue_service.next_send_at_by_campaign([c.id for c in campaigns])
    send_window_by_campaign = queue_service.send_window_by_campaign([c.id for c in campaigns])
    first_send_by_campaign = {campaign_id: window[0] for campaign_id, window in send_window_by_campaign.items()}
    last_send_by_campaign = {campaign_id: window[1] for campaign_id, window in send_window_by_campaign.items()}
    # System campaigns have no EmailQueue rows: their next send lives in the planned SMS queue.
    for campaign in campaigns:
        if campaign.system_kind != SMS_AUTO_RELANCE_KIND:
            continue
        first_planned = (
            db.query(SmsAutoQueue.scheduled_at)
            .filter(SmsAutoQueue.campaign_id == campaign.id, SmsAutoQueue.status == "pending")
            .order_by(SmsAutoQueue.scheduled_at.asc())
            .first()
        )
        if first_planned:
            next_send_at_by_campaign[campaign.id] = first_planned[0]
    return CampaignListResponse(
        campaigns=[
            CampaignResponse(
                id=c.id,
                user_id=c.user_id,
                name=c.name,
                description=c.description,
                status=c.status,
                channel=c.channel,
                sms_template_key=c.sms_template_key,
                system_kind=c.system_kind,
                module_key=module_keys[c.id],
                template_id=c.template_id,
                ab_template_id_b=c.ab_template_id_b,
                send_delay_minutes=c.send_delay_minutes,
                follow_up_delay_days=c.follow_up_delay_days,
                behavior_personalized_followups=c.behavior_personalized_followups,
                include_video=c.include_video,
                max_emails_per_day=c.max_emails_per_day,
                started_at=c.started_at,
                scheduled_launch_at=c.scheduled_launch_at,
                scheduled_launch_error=c.scheduled_launch_error,
                created_at=c.created_at,
                updated_at=c.updated_at,
                prospects_count=len(c.prospects),
                next_send_at=next_send_at_by_campaign.get(c.id),
                first_send_at=first_send_by_campaign.get(c.id),
                last_send_at=last_send_by_campaign.get(c.id),
            )
            for c in campaigns
        ],
        total=total,
        upcoming_sends_7d=queue_service.count_upcoming_sends(current_user.id, campaign_ids=module_campaign_ids),
    )


@router.get("/forecast", response_model=CampaignForecastResponse)
async def get_campaign_forecast(
    start: str | None = Query(None, description="Window start as ISO datetime (UTC); defaults to today 00:00 UTC"),
    days: int = Query(7, ge=1, le=31),
    module_key: str | None = Query(None, description="Forecast the sends of this module's campaigns only"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignForecastResponse:
    """
    Return the week-ahead send forecast across all of the user's campaigns, or those of one module when it is named.

    Declared before ``/{campaign_id}`` so the literal path is not captured by the id param.
    The caller passes ``start`` as the exact UTC instant of the local week start, so day grouping
    on the client lands each send on the right local day.
    """
    window_start: datetime = _parse_forecast_start(start)
    queue_service = CampaignQueueService(db)
    items = queue_service.build_forecast(
        current_user.id,
        window_start,
        days,
        campaign_ids=campaign_module_service.build_campaign_id_filter(db, current_user.id, module_key),
        should_include_automated_sms=campaign_module_service.should_include_automated_sms(module_key),
    )
    return CampaignForecastResponse(
        items=items,
        range_start=window_start,
        range_end=window_start + timedelta(days=days),
    )


@router.get("/prospect-memberships")
async def get_prospect_campaign_memberships(
    module_key: str | None = Query(None, description="Name only the campaigns of this module"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return, per prospect, the user's campaigns it already belongs to (add-prospects picker badges).

    Declared before ``/{campaign_id}`` so the literal path is not captured by the id param.
    """
    memberships = campaign_service.get_prospect_campaign_memberships(
        db,
        current_user.id,
        campaign_ids=campaign_module_service.build_campaign_id_filter(db, current_user.id, module_key),
    )
    return {"memberships": memberships}


@router.get("/{campaign_id}", response_model=CampaignDetailResponse)
async def get_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get a campaign with its prospects and follow-up sequence."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    return _detail_response(db, campaign)


@router.patch("/{campaign_id}", response_model=CampaignDetailResponse)
async def update_campaign(
    campaign_id: int,
    campaign_data: CampaignUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update a campaign's name, description, or status."""
    if _is_system_auto_relance(_get_or_404(db, campaign_id, current_user.id)):
        _refuse_system_management()
    campaign = campaign_service.update_campaign(db, campaign_id, current_user.id, campaign_data)
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return _detail_response(db, campaign)


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permanently delete a campaign and its queue items."""
    if _is_system_auto_relance(_get_or_404(db, campaign_id, current_user.id)):
        _refuse_system_management()
    deleted = campaign_service.delete_campaign(db, campaign_id, current_user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")


@router.patch("/{campaign_id}/settings", response_model=CampaignDetailResponse)
async def update_campaign_settings(
    campaign_id: int,
    settings: CampaignSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignDetailResponse:
    """
    Update campaign send configuration.

    All fields are optional — only supplied values are changed.
    When ``follow_ups`` is provided it fully **replaces** the existing sequence.
    This endpoint is safe to call on active campaigns: changes apply to all
    queue items that have not been dispatched yet.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)
    _refuse_invalid_follow_ups(
        campaign,
        settings.follow_ups if settings.follow_ups is not None else _saved_steps(campaign),
        first_contact_key=settings.sms_template_key or campaign.sms_template_key,
    )

    if settings.template_id is not None:
        campaign.template_id = settings.template_id
    if settings.sms_template_key is not None:
        if _is_system_auto_relance(campaign):
            from enums.sms_template_category import SmsTemplateCategory
            from services.sms.templates import find_sms_template
            from services.sms_config_service import sms_config_service

            template = find_sms_template(settings.sms_template_key)
            if template is None or template.category is not SmsTemplateCategory.FOLLOW_UP:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Modèle inconnu : la campagne J+30 utilise un modèle de relance de la bibliothèque.",
                )
            # The campaign and Paramètres → Relance SMS drive the same content: keep one truth.
            config = sms_config_service.get(db, current_user.id)
            if config is not None:
                config.relance_template_key = settings.sms_template_key
        campaign.sms_template_key = settings.sms_template_key
    if settings.disable_ab:
        campaign.ab_template_id_b = None
    elif settings.ab_template_id_b is not None:
        campaign.ab_template_id_b = settings.ab_template_id_b
    if settings.send_delay_minutes is not None:
        campaign.send_delay_minutes = settings.send_delay_minutes
    if settings.clear_max_emails_per_day:
        campaign.max_emails_per_day = None
    elif settings.max_emails_per_day is not None:
        campaign.max_emails_per_day = settings.max_emails_per_day
    if settings.behavior_personalized_followups is not None:
        campaign.behavior_personalized_followups = settings.behavior_personalized_followups
    if settings.include_video is not None:
        campaign.include_video = settings.include_video

    if settings.follow_ups is not None:
        # Replace the entire follow-up sequence.
        db.execute(delete(CampaignFollowUp).where(CampaignFollowUp.campaign_id == campaign_id))
        for i, fu in enumerate(settings.follow_ups, start=1):
            db.add(
                CampaignFollowUp(
                    campaign_id=campaign_id,
                    template_id=fu.template_id,
                    sms_template_key=fu.sms_template_key,
                    delay_days=fu.delay_days,
                    position=i,
                )
            )

    db.commit()
    db.refresh(campaign)
    return _detail_response(db, campaign)


@router.post("/{campaign_id}/prospects", response_model=CampaignDetailResponse)
async def add_prospects_to_campaign(
    campaign_id: int,
    data: CampaignProspectAdd,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add prospects to a campaign; on a launched one, also report who could not join the send queue yet."""
    if _is_system_auto_relance(_get_or_404(db, campaign_id, current_user.id)):
        _refuse_system_management()
    campaign, enqueue_result = campaign_service.add_prospects_to_campaign(
        db, campaign_id, current_user.id, data.prospect_ids
    )
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    outcome: CampaignEnqueueOutcome | None = None
    if enqueue_result is not None:
        outcome = CampaignEnqueueOutcome(
            enqueued=enqueue_result.enqueued,
            skipped_no_demo=[
                CampaignSkippedProspect(id=int(entry["id"]), name=str(entry["name"]))
                for entry in enqueue_result.skipped_no_demo
            ],
            skipped_no_video=[
                CampaignSkippedProspect(id=int(entry["id"]), name=str(entry["name"]))
                for entry in enqueue_result.skipped_no_video
            ],
            skipped_without_offer=_offer_skips(enqueue_result),
            skipped_locked=[
                CampaignSkippedProspect(id=int(entry["id"]), name=str(entry["name"]))
                for entry in enqueue_result.skipped_locked
            ],
        )
    return _detail_response(db, campaign, enqueue_outcome=outcome)


@router.patch("/{campaign_id}/prospects/reorder", response_model=CampaignDetailResponse)
async def reorder_campaign_prospects(
    campaign_id: int,
    data: CampaignProspectReorder,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignDetailResponse:
    """Set the campaign's prospect send order (drag & drop) and re-date the pending queue to match."""
    if _is_system_auto_relance(_get_or_404(db, campaign_id, current_user.id)):
        _refuse_system_management()
    campaign = campaign_service.reorder_prospects(db, campaign_id, current_user.id, data.prospect_ids)
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return _detail_response(db, campaign)


@router.delete("/{campaign_id}/prospects/{prospect_id}", response_model=CampaignDetailResponse)
async def remove_prospect_from_campaign(
    campaign_id: int,
    prospect_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a prospect from a campaign."""
    if _is_system_auto_relance(_get_or_404(db, campaign_id, current_user.id)):
        _refuse_system_management()
    campaign = campaign_service.remove_prospect_from_campaign(db, campaign_id, current_user.id, prospect_id)
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return _detail_response(db, campaign)


@router.post("/{campaign_id}/follow-ups", response_model=CampaignFollowUpResponse)
async def add_follow_up(
    campaign_id: int,
    data: CampaignFollowUpCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignFollowUpResponse:
    """Append a follow-up step to the campaign sequence."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    _refuse_invalid_follow_ups(campaign, [*_saved_steps(campaign), data], first_contact_key=campaign.sms_template_key)

    # Auto-set position to last + 1 if not supplied or already taken.
    max_pos: int = (
        db.execute(
            select(func.max(CampaignFollowUp.position)).where(CampaignFollowUp.campaign_id == campaign_id)
        ).scalar()
        or 0
    )

    fu = CampaignFollowUp(
        campaign_id=campaign_id,
        template_id=data.template_id,
        sms_template_key=data.sms_template_key,
        delay_days=data.delay_days,
        position=max_pos + 1,
    )
    db.add(fu)
    db.commit()
    db.refresh(fu)

    return _follow_up_response(fu)


@router.patch("/{campaign_id}/follow-ups/{followup_id}", response_model=CampaignFollowUpResponse)
async def update_follow_up(
    campaign_id: int,
    followup_id: int,
    data: CampaignFollowUpUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignFollowUpResponse:
    """Update a follow-up step (template, delay, or position)."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    fu: CampaignFollowUp | None = db.get(CampaignFollowUp, followup_id)
    if not fu or fu.campaign_id != campaign_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up not found")
    if data.sms_template_key is not None:
        updated_steps: list[CampaignFollowUpCreate] = [
            step.model_copy(update={"sms_template_key": data.sms_template_key})
            if step.position == fu.position
            else step
            for step in _saved_steps(campaign)
        ]
        _refuse_invalid_follow_ups(campaign, updated_steps, first_contact_key=campaign.sms_template_key)

    if data.template_id is not None:
        fu.template_id = data.template_id
    if data.sms_template_key is not None:
        fu.sms_template_key = data.sms_template_key
    if data.delay_days is not None:
        fu.delay_days = data.delay_days
    if data.position is not None:
        fu.position = data.position

    db.commit()
    db.refresh(fu)

    return _follow_up_response(fu)


@router.delete("/{campaign_id}/follow-ups/{followup_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_follow_up(
    campaign_id: int,
    followup_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a follow-up step from the campaign sequence."""
    _get_or_404(db, campaign_id, current_user.id)
    fu: CampaignFollowUp | None = db.get(CampaignFollowUp, followup_id)
    if not fu or fu.campaign_id != campaign_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up not found")
    db.delete(fu)
    db.commit()


@router.post("/{campaign_id}/launch")
async def launch_campaign(
    campaign_id: int,
    launch_data: LaunchCampaignRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Activate a campaign and populate the send queue.

    Uses the campaign's stored ``template_id`` when not overridden in the
    request body.  Emails are sent via the user's Resend configuration — no
    account selection.  The queue dispatches one email every
    ``send_delay_minutes`` minutes.  A/B testing is enabled automatically when
    the campaign (or the request) provides ``ab_template_id_b``.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)
    if _is_system_auto_relance(campaign):
        _refuse_system_management()

    overrides = CampaignLaunchOverrides(
        template_id=launch_data.template_id,
        ab_template_id_b=launch_data.ab_template_id_b,
        follow_up_template_id=launch_data.follow_up_template_id,
        follow_up_delay_days=launch_data.follow_up_delay_days,
        send_delay_minutes=launch_data.send_delay_minutes,
    )
    refusal: str | None = campaign_launch_service.refusal(db, campaign, overrides)
    if refusal is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=refusal)
    _drop_scheduled_launch(db, campaign)
    outcome = campaign_launch_service.launch(db, campaign, overrides)

    result = outcome.enqueue_result
    return {
        "success": True,
        "enqueued": result.enqueued,
        "skipped_no_demo": result.skipped_no_demo,
        "skipped_no_video": [] if campaign.channel == "sms" else result.skipped_no_video,
        "skipped_without_offer": [skip.model_dump() for skip in _offer_skips(result)],
        "skipped_locked": result.skipped_locked,
        "message": outcome.message,
    }


@router.put("/{campaign_id}/scheduled-launch", response_model=CampaignDetailResponse)
async def schedule_campaign_launch(
    campaign_id: int,
    payload: CampaignScheduledLaunchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignDetailResponse:
    """Schedule the launch of a draft campaign at a date and time, or move a launch already scheduled."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    if _is_system_auto_relance(campaign):
        _refuse_system_management()
    try:
        campaign_scheduled_launch_service.schedule(db, campaign, payload.scheduled_at)
    except CampaignLaunchUnderwayError as underway:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(underway)) from underway
    except CampaignScheduledLaunchError as refusal:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(refusal)) from refusal
    return _detail_response(db, campaign)


@router.delete("/{campaign_id}/scheduled-launch", response_model=CampaignDetailResponse)
async def cancel_campaign_scheduled_launch(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignDetailResponse:
    """Cancel the scheduled launch of a campaign; the campaign stays a draft."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    _drop_scheduled_launch(db, campaign)
    return _detail_response(db, campaign)


@router.post("/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Pause a running campaign — pending emails are cancelled."""
    campaign = _get_or_404(db, campaign_id, current_user.id)

    # The J+30 system campaign IS the auto-relance: pausing it flips the Paramètres toggle
    # and holds back the planned rows right away.
    if _is_system_auto_relance(campaign):
        from services.sms_config_service import sms_config_service

        config = sms_config_service.get(db, current_user.id)
        if config is not None:
            sms_config_service.set_automation(
                db,
                current_user.id,
                auto_relance_enabled=False,
                auto_relance_after_days=config.auto_relance_after_days,
            )
        pending_rows = (
            db.query(SmsAutoQueue)
            .filter(SmsAutoQueue.campaign_id == campaign.id, SmsAutoQueue.status == "pending")
            .all()
        )
        for row in pending_rows:
            row.status = "cancelled"
            row.skip_reason = "Automatisation désactivée"
        db.commit()
        return {"success": True, "cancelled": len(pending_rows)}

    campaign.status = CampaignStatus.PAUSED.value
    db.commit()

    queue_service = CampaignQueueService(db)
    cancelled = queue_service.cancel_campaign_queue(campaign_id)
    return {"success": True, "cancelled": cancelled}


@router.post("/{campaign_id}/resume")
async def resume_campaign(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Resume a paused campaign.

    Re-enqueues prospects that haven't been sent a J1 yet; those a pause cancelled are re-enqueued,
    while a prospect already sent a J1 is never re-added.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)

    # The J+30 system campaign IS the auto-relance: resuming it flips the toggle back on
    # and replans immediately so the queue reappears without waiting for a worker pass.
    if _is_system_auto_relance(campaign):
        from services.sms_automation_service import sms_automation_service
        from services.sms_config_service import sms_config_service

        config = sms_config_service.get(db, current_user.id)
        if config is None or not config.sender:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Configurez un expéditeur SMS (Paramètres → Relance SMS) avant de relancer cette campagne.",
            )
        sms_config_service.set_automation(
            db,
            current_user.id,
            auto_relance_enabled=True,
            auto_relance_after_days=config.auto_relance_after_days,
        )
        sms_automation_service.plan(db)
        return {"success": True}

    # SQLEnum loads status as a CampaignStatus member, so compare on its value, not the member.
    current_status = getattr(campaign.status, "value", campaign.status)
    if current_status not in (CampaignStatus.PAUSED.value, CampaignStatus.DRAFT.value):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Seules les campagnes en pause ou brouillon peuvent être relancées",
        )

    # SMS campaigns need an SMS sender, not a template / Resend.
    if campaign.channel == "sms":
        from services.sms_config_service import sms_config_service

        sms_config = sms_config_service.get(db, current_user.id)
        if sms_config is None or not sms_config.sender:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Expéditeur SMS manquant — Paramètres → Relance SMS",
            )
        _drop_scheduled_launch(db, campaign)
        campaign.status = CampaignStatus.ACTIVE.value
        db.commit()
        result = CampaignQueueService(db).enqueue_campaign(campaign)
        return {
            "success": True,
            "enqueued": result.enqueued,
            "skipped_no_demo": result.skipped_no_demo,
            "skipped_no_video": [],
            "skipped_without_offer": [skip.model_dump() for skip in _offer_skips(result)],
        }

    if not campaign.template_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Configurez un template J1 avant de reprendre",
        )
    if not campaign_launch_service.has_resend_config(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Configuration Resend manquante — Paramètres → Configuration Resend",
        )

    _drop_scheduled_launch(db, campaign)
    campaign.status = CampaignStatus.ACTIVE.value
    db.commit()

    queue_service = CampaignQueueService(db)
    result = queue_service.enqueue_campaign(
        campaign,
        template_id=campaign.template_id,
        ab_template_id_b=campaign.ab_template_id_b,
    )
    return {
        "success": True,
        "enqueued": result.enqueued,
        "skipped_no_demo": result.skipped_no_demo,
        "skipped_no_video": result.skipped_no_video,
        "skipped_without_offer": [skip.model_dump() for skip in _offer_skips(result)],
    }


@router.post("/{campaign_id}/send-now")
async def send_now(
    campaign_id: int,
    data: SendNowRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Immediately dispatch a follow-up email to a specific prospect,
    bypassing the scheduled queue.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)
    if not campaign_launch_service.has_resend_config(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Configuration Resend manquante — Paramètres → Configuration Resend",
        )

    queue_service = CampaignQueueService(db)
    result = await queue_service.send_followup_now(
        campaign=campaign,
        prospect_id=data.prospect_id,
        template_id=data.template_id,
    )
    return result


@router.get("/{campaign_id}/queue")
async def get_campaign_queue(
    campaign_id: int,
    queue_status: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return queue items for a campaign ordered by scheduled_at."""
    campaign = _get_or_404(db, campaign_id, current_user.id)

    # The J+30 system campaign's queue lives in the planned SMS rows, served in the same shape.
    if _is_system_auto_relance(campaign):
        base = db.query(SmsAutoQueue).filter(SmsAutoQueue.campaign_id == campaign.id)
        if queue_status:
            base = base.filter(SmsAutoQueue.status == queue_status)
        rows = base.order_by(SmsAutoQueue.scheduled_at.asc()).offset(offset).limit(limit).all()
        pending_planned = (
            db.query(SmsAutoQueue.id)
            .filter(SmsAutoQueue.campaign_id == campaign.id, SmsAutoQueue.status == "pending")
            .count()
        )
        prospect_ids = {row.prospect_id for row in rows}
        prospects_by_id = (
            {p.id: p for p in db.query(ProspectDB).filter(ProspectDB.id.in_(prospect_ids)).all()}
            if prospect_ids
            else {}
        )
        return {
            "pending_count": pending_planned,
            "items": [
                {
                    "id": row.id,
                    "queue_type": "followup",
                    "status": row.status,
                    "scheduled_at": row.scheduled_at.isoformat(),
                    "prospect_id": row.prospect_id,
                    "prospect_name": (
                        prospects_by_id[row.prospect_id].name if row.prospect_id in prospects_by_id else None
                    ),
                    "prospect_email": (
                        prospects_by_id[row.prospect_id].email if row.prospect_id in prospects_by_id else None
                    ),
                    "prospect_timezone": CampaignQueueService.prospect_timezone(prospects_by_id.get(row.prospect_id)),
                    "ab_variant": None,
                    "follow_up_index": 1,
                    "email_log_id": None,
                    "skip_reason": row.skip_reason,
                }
                for row in rows
            ],
        }

    queue_service = CampaignQueueService(db)
    items = queue_service.get_queue_items(campaign_id, status=queue_status, limit=limit, offset=offset)
    pending = queue_service.get_pending_count(campaign_id)

    return {
        "pending_count": pending,
        "items": [
            {
                "id": i.id,
                "queue_type": i.queue_type,
                "status": i.status,
                "scheduled_at": i.scheduled_at.isoformat(),
                "prospect_id": i.prospect_id,
                "prospect_name": i.prospect.name if i.prospect else None,
                "prospect_email": i.prospect.email if i.prospect else None,
                "prospect_timezone": CampaignQueueService.prospect_timezone(i.prospect),
                "ab_variant": i.ab_variant,
                "follow_up_index": i.follow_up_index,
                "email_log_id": i.email_log_id,
                "skip_reason": i.skip_reason,
            }
            for i in items
        ],
    }


@router.post("/{campaign_id}/queue/{queue_id}/cancel")
async def cancel_queue_item(
    campaign_id: int,
    queue_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Cancel a single pending queue item so it is never sent.

    The row is marked ``skipped`` with a manual reason and can be re-sent later
    via the resend endpoint.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)

    if _is_system_auto_relance(campaign):
        planned: SmsAutoQueue | None = db.get(SmsAutoQueue, queue_id)
        if planned is None or planned.campaign_id != campaign.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Élément de file introuvable")
        if planned.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Seul un envoi en attente peut être annulé."
            )
        planned.status = "cancelled"
        planned.skip_reason = "Annulé manuellement"
        db.commit()
        return {"success": True, "id": planned.id, "status": planned.status}

    item: EmailQueue | None = db.get(EmailQueue, queue_id)
    if item is None or item.campaign_id != campaign_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Élément de file introuvable")

    try:
        CampaignQueueService(db).cancel_queue_item(item)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return {"success": True, "id": item.id, "status": item.status}


@router.post("/{campaign_id}/queue/{queue_id}/resend")
async def resend_queue_item(
    campaign_id: int,
    queue_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Re-queue a skipped or failed item so the worker sends it at the next allowed moment.

    Used to send a follow-up that had been skipped — cancelled by hand, or by an
    earlier auto-skip rule — or a first message whose send failed on a network error.
    Inside the sending window it leaves on the next tick; otherwise at the next window start.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)

    if _is_system_auto_relance(campaign):
        planned: SmsAutoQueue | None = db.get(SmsAutoQueue, queue_id)
        if planned is None or planned.campaign_id != campaign.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Élément de file introuvable")
        if planned.status not in ("skipped", "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Seul un envoi sauté ou annulé peut être replanifié.",
            )
        planned.scheduled_at = france_send_window.to_utc_naive(
            france_send_window.next_open_slot(france_send_window.now())
        )
        planned.status = "pending"
        planned.skip_reason = None
        db.commit()
        return {
            "success": True,
            "id": planned.id,
            "status": planned.status,
            "scheduled_at": planned.scheduled_at.isoformat(),
        }

    if not campaign_launch_service.has_resend_config(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Configuration Resend manquante — Paramètres → Configuration Resend",
        )
    item: EmailQueue | None = db.get(EmailQueue, queue_id)
    if item is None or item.campaign_id != campaign_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Élément de file introuvable")

    try:
        CampaignQueueService(db).requeue_item(item)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return {"success": True, "id": item.id, "status": item.status, "scheduled_at": item.scheduled_at.isoformat()}


@router.post("/{campaign_id}/backfill-ready")
async def backfill_ready_prospects(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Add every now-ready prospect of an active campaign to its send queue.

    Manual backfill for prospects skipped at launch (no demo/video then) whose media is now ready: the
    video-ready auto-enqueue only fires the moment a video finishes, so this catches up prospects that
    were already ready. Reuses the per-prospect guard, so already-queued/sent/cancelled prospects are
    left untouched; the pending sends are then re-dated to the table order, so each newcomer takes the
    day its position says rather than the queue's tail.
    """
    campaign = _get_or_404(db, campaign_id, current_user.id)
    current_status = getattr(campaign.status, "value", campaign.status)
    if current_status != CampaignStatus.ACTIVE.value:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="La campagne doit être active pour ajouter des prospects prêts.",
        )
    if not campaign_launch_service.has_resend_config(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Configuration Resend manquante — Paramètres → Configuration Resend",
        )
    added = CampaignQueueService(db).backfill_ready_prospects(campaign)
    return {"success": True, "enqueued": added}


@router.get("/{campaign_id}/videos", response_model=CampaignVideosResponse)
async def get_campaign_videos(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignVideosResponse:
    """Where the videos of the campaign's demo sites stand, and whether the owner's PC is on to build them."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    return CampaignVideosService.summarize(db, campaign)


@router.get("/{campaign_id}/storyblok-spaces", response_model=CampaignStoryblokSpacesResponse)
async def get_campaign_storyblok_spaces(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignStoryblokSpacesResponse:
    """Which Storyblok spaces of the campaign's demo sites can be released together, and which stay."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    return await CampaignStoryblokSpacesService.summarize(db, campaign)


@router.post("/{campaign_id}/videos/requests", response_model=CampaignVideoRequestsResponse)
async def request_campaign_videos(
    campaign_id: int,
    payload: CampaignVideoRequestsCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignVideoRequestsResponse:
    """Ask the owner's PC for the videos the campaign's demo sites lack (``redo``: for all of them)."""
    campaign = _get_or_404(db, campaign_id, current_user.id)
    return CampaignVideosService.request_videos(db, campaign, should_redo_all_videos=payload.redo)


@router.get("/{campaign_id}/stats", response_model=CampaignStats)
async def get_campaign_stats(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get delivery, open, click rates and optional A/B breakdown."""
    stats = campaign_service.get_campaign_stats(db, campaign_id, current_user.id)
    if not stats:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return stats


@router.get("/results/benchmarks", response_model=CampaignBenchmarksResponse)
async def get_campaign_benchmarks(
    module_key: str | None = Query(None, description="Compare only the campaigns of this module"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignBenchmarksResponse:
    """Stage counts of the user's campaigns, a module's when it is named, to compare one campaign against the others."""
    return await campaign_results_service.build_benchmarks(
        db,
        current_user.id,
        campaign_ids=campaign_module_service.build_campaign_id_filter(db, current_user.id, module_key),
    )


@router.get("/{campaign_id}/results", response_model=CampaignResultsResponse)
async def get_campaign_results(
    campaign_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignResultsResponse:
    """What the campaign's mails produced, prospect by prospect: sends, human visits, replies and sales."""
    results = await campaign_results_service.build(db, current_user.id, campaign_id)
    if results is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return results


@router.post("/{campaign_id}/replies", response_model=CampaignResultsReply, status_code=status.HTTP_201_CREATED)
async def add_campaign_manual_reply(
    campaign_id: int,
    payload: CampaignManualReplyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CampaignResultsReply:
    """Record a reply that reached the user outside the app, so the campaign's results count it."""
    return campaign_results_service.add_manual_reply(db, current_user.id, campaign_id, payload)
