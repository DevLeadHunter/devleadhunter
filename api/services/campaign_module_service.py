"""
The product module each campaign belongs to, so that a module's campaign screens show its campaigns alone.

A campaign's messages decide, read as the campaign engine reads them for the cross-module lock: the module whose offer
its email templates sell, or its first SMS's. A template's module follows its variables, so the campaign's is read anew
on each request rather than stored. The J+30 relance campaign is the websites module's. A campaign none of whose messages
is chosen yet stays with the module it was created from.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from core.product_modules.contract import WEBSITES_MODULE_KEY
from models.campaign import Campaign
from models.email_template import EmailTemplate
from services.campaign_queue_service import CampaignQueueService
from services.sms.templates import find_sms_template
from services.sms_auto_campaign_service import SMS_AUTO_RELANCE_KIND


class CampaignModuleService:
    """Files each campaign under its product module, as the campaign list, the forecast and the pickers read it."""

    def module_key_of(self, db: Session, campaign: Campaign) -> str:
        """
        The product module a campaign belongs to.

        Args:
            db: Active database session.
            campaign: One of the user's campaigns.

        Returns:
            The module whose offer its messages sell (``websites`` for the demo site and the J+30 relance), else, while
            no message is chosen, the module it was created from.
        """
        if campaign.system_kind == SMS_AUTO_RELANCE_KIND:
            return WEBSITES_MODULE_KEY
        if campaign.channel == "sms":
            if not campaign.sms_template_key:
                return campaign.created_from_module_key
            return CampaignQueueService.sms_template_module(find_sms_template(campaign.sms_template_key))
        if not self._email_template_ids(campaign):
            return campaign.created_from_module_key
        return CampaignQueueService(db).email_campaign_module_key(campaign)

    def module_keys_of(self, db: Session, campaigns: Sequence[Campaign]) -> dict[int, str]:
        """
        The product module of each campaign, the email templates they send read in one query.

        Args:
            db: Active database session.
            campaigns: Campaigns of one user.

        Returns:
            The module key by campaign id.
        """
        # Held until the modules are read: the session keeps rows by weak reference, and would read each template again.
        email_templates: list[EmailTemplate] = self._load_email_templates(db, campaigns)
        module_keys: dict[int, str] = {campaign.id: self.module_key_of(db, campaign) for campaign in campaigns}
        del email_templates
        return module_keys

    def campaign_ids_of_module(self, db: Session, user_id: int, module_key: str) -> set[int]:
        """
        The ids of the user's campaigns that belong to a module.

        Args:
            db: Active database session.
            user_id: Owner of the campaigns.
            module_key: A module key such as ``websites`` or ``ai-assistant``.

        Returns:
            The ids of the module's campaigns.
        """
        campaigns: list[Campaign] = list(
            db.execute(
                select(Campaign).options(selectinload(Campaign.follow_ups)).where(Campaign.user_id == user_id)
            ).scalars()
        )
        module_keys: dict[int, str] = self.module_keys_of(db, campaigns)
        return {campaign_id for campaign_id, campaign_module in module_keys.items() if campaign_module == module_key}

    def campaign_ids_scoped_to(self, db: Session, user_id: int, module_key: str | None) -> set[int] | None:
        """
        The ids of the campaigns a request is scoped to.

        Args:
            db: Active database session.
            user_id: Owner of the campaigns.
            module_key: The module open in the dashboard; None when the request names none.

        Returns:
            The ids of the module's campaigns, or None when no module is named: every campaign is in scope.
        """
        if module_key is None:
            return None
        return self.campaign_ids_of_module(db, user_id, module_key)

    @staticmethod
    def shows_automated_sms(module_key: str | None) -> bool:
        """
        Whether a module's forecast shows the automated SMS: the J+30 relance and the cold SMS sell the demo site.

        Args:
            module_key: The module open in the dashboard; None when the caller names none.

        Returns:
            True for the websites module, and when no module is named.
        """
        return module_key is None or module_key == WEBSITES_MODULE_KEY

    @staticmethod
    def _email_template_ids(campaign: Campaign) -> set[int]:
        """The email templates a campaign sends: its first email's variants, its relances and its legacy relance."""
        candidate_ids: list[int | None] = [
            campaign.template_id,
            campaign.ab_template_id_b,
            campaign.follow_up_template_id,
            *(step.template_id for step in campaign.follow_ups),
        ]
        return {template_id for template_id in candidate_ids if template_id is not None}

    def _load_email_templates(self, db: Session, campaigns: Sequence[Campaign]) -> list[EmailTemplate]:
        """The email templates the campaigns send, read in one query."""
        template_ids: set[int] = {
            template_id for campaign in campaigns for template_id in self._email_template_ids(campaign)
        }
        if not template_ids:
            return []
        return list(db.execute(select(EmailTemplate).where(EmailTemplate.id.in_(template_ids))).scalars())


campaign_module_service = CampaignModuleService()
