"""The conversations an owner had with a module's assistant: kept, listed by day and found again by their words."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from models.module_assistant_conversation import ModuleAssistantConversation
from schemas.module_assistant import (
    AssistantConversationGroup,
    AssistantConversationLine,
    AssistantConversationList,
    AssistantSavedExchange,
)
from services.french_date_formatter import FrenchDateFormatter
from services.send_policy_service import SENDER_TIMEZONE
from services.text_normalizer import TextNormalizer


class AssistantConversationError(Exception):
    """A conversation cannot be kept as asked; the message says why, in French."""


class ModuleAssistantConversations:
    """Keeps the conversations with a module's assistant and hands them back by day."""

    TITLE_MAXIMUM_LENGTH: ClassVar[int] = 200
    EXCHANGES_KEPT: ClassVar[int] = 80
    ANSWER_MAXIMUM_BYTES: ClassVar[int] = 120_000
    CONVERSATIONS_LISTED: ClassVar[int] = 300
    _DAYS_NAMED_BY_THEIR_DATE: ClassVar[int] = 6
    _DAYS_OF_LAST_WEEK: ClassVar[int] = 13
    FULL_CONVERSATION_REFUSAL: ClassVar[str] = "Cette conversation est trop longue. Commencez-en une nouvelle."
    HEAVY_ANSWER_REFUSAL: ClassVar[str] = "Cette réponse est trop lourde pour être gardée."

    def list_by_day(
        self, db: Session, user_id: int, module_key: str, *, text: str | None = None, now: datetime | None = None
    ) -> AssistantConversationList:
        """
        The owner's conversations with one module's assistant, the latest first, under the day of their last answer.

        Args:
            db: Active database session.
            user_id: The owner.
            module_key: The module.
            text: Words a conversation must hold, in one of its questions, the words of an answer or a name an
                answer listed, whatever their case and accents; None for every conversation.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The conversations by day.
        """
        moment: datetime = now or naive_utc_now()
        listed = select(ModuleAssistantConversation).where(
            ModuleAssistantConversation.user_id == user_id, ModuleAssistantConversation.module_key == module_key
        )
        words: str = (text or "").strip()
        if words:
            listed = listed.where(
                ModuleAssistantConversation.search_text.contains(TextNormalizer.fold(words), autoescape=True)
            )
        conversations: list[ModuleAssistantConversation] = list(
            db.execute(
                listed.order_by(
                    ModuleAssistantConversation.updated_at.desc(), ModuleAssistantConversation.id.desc()
                ).limit(self.CONVERSATIONS_LISTED)
            ).scalars()
        )
        groups: list[AssistantConversationGroup] = []
        for conversation in conversations:
            label: str = self.build_day_label(conversation.updated_at, moment)
            if not groups or groups[-1].label != label:
                groups.append(AssistantConversationGroup(label=label, conversations=[]))
            groups[-1].conversations.append(AssistantConversationLine(id=conversation.id, title=conversation.title))
        return AssistantConversationList(groups=groups)

    def get(
        self, db: Session, user_id: int, module_key: str, conversation_id: int
    ) -> ModuleAssistantConversation | None:
        """
        One conversation of the owner with a module's assistant.

        Args:
            db: Active database session.
            user_id: The owner.
            module_key: The module.
            conversation_id: The conversation.

        Returns:
            The conversation, None when the owner has none with that id for that module.
        """
        return db.execute(
            select(ModuleAssistantConversation).where(
                ModuleAssistantConversation.id == conversation_id,
                ModuleAssistantConversation.user_id == user_id,
                ModuleAssistantConversation.module_key == module_key,
            )
        ).scalar_one_or_none()

    def start(
        self,
        db: Session,
        user_id: int,
        module_key: str,
        exchange: AssistantSavedExchange,
        now: datetime | None = None,
    ) -> ModuleAssistantConversation:
        """
        Keep a new conversation, from its first question and the answer it got.

        Args:
            db: Active database session.
            user_id: The owner.
            module_key: The module.
            exchange: The first question and its answer.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The conversation, named after its first question.

        Raises:
            AssistantConversationError: When the answer is too heavy to be kept.
        """
        moment: datetime = now or naive_utc_now()
        conversation = ModuleAssistantConversation(
            user_id=user_id,
            module_key=module_key,
            title=exchange.question[: self.TITLE_MAXIMUM_LENGTH],
            exchanges=[self._build_stored_exchange(exchange)],
            search_text=self._build_search_text(exchange),
            created_at=moment,
            updated_at=moment,
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        return conversation

    def add_exchange(
        self,
        db: Session,
        conversation: ModuleAssistantConversation,
        exchange: AssistantSavedExchange,
        now: datetime | None = None,
    ) -> ModuleAssistantConversation:
        """
        Keep one more question of a conversation, with its answer.

        Args:
            db: Active database session.
            conversation: The conversation.
            exchange: The question and its answer.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The conversation, now the latest of the list.

        Raises:
            AssistantConversationError: When the conversation is full or the answer too heavy to be kept.
        """
        if len(conversation.exchanges) >= self.EXCHANGES_KEPT:
            raise AssistantConversationError(self.FULL_CONVERSATION_REFUSAL)
        conversation.exchanges = [*conversation.exchanges, self._build_stored_exchange(exchange)]
        conversation.search_text = f"{conversation.search_text}\n{self._build_search_text(exchange)}"
        conversation.updated_at = now or naive_utc_now()
        db.commit()
        db.refresh(conversation)
        return conversation

    @classmethod
    def build_day_label(cls, moment: datetime, now: datetime) -> str:
        """
        The title a conversation is listed under, on the clock of France.

        Args:
            moment: When its latest question was answered (naive UTC).
            now: The current instant (naive UTC).

        Returns:
            « Aujourd’hui », « Hier », the day for the days before (« Samedi 5 décembre »), « La semaine dernière »
            for the week before those, else the month (« Novembre 2026 »).
        """
        zone: ZoneInfo = ZoneInfo(SENDER_TIMEZONE)
        local_moment: datetime = moment.replace(tzinfo=UTC).astimezone(zone)
        today: date = now.replace(tzinfo=UTC).astimezone(zone).date()
        days_ago: int = (today - local_moment.date()).days
        if days_ago <= 0:
            return "Aujourd’hui"
        if days_ago == 1:
            return "Hier"
        if days_ago <= cls._DAYS_NAMED_BY_THEIR_DATE:
            weekday: str = FrenchDateFormatter.WEEKDAYS[local_moment.weekday()]
            return f"{weekday.capitalize()} {FrenchDateFormatter.day_month(local_moment)}"
        if days_ago <= cls._DAYS_OF_LAST_WEEK:
            return "La semaine dernière"
        return FrenchDateFormatter.month_year(local_moment.date()).capitalize()

    @staticmethod
    def _build_search_text(exchange: AssistantSavedExchange) -> str:
        """
        The words of an exchange a search looks in.

        Args:
            exchange: A question and its answer.

        Returns:
            The question, the words of the answer and the names of its lines, one per line, in lower case and
            without accents.
        """
        words: list[str] = [exchange.question]
        answer_text: object = exchange.answer.get("text")
        if isinstance(answer_text, str):
            words.append(answer_text)
        rows: object = exchange.answer.get("rows")
        if isinstance(rows, list):
            words.extend(row["title"] for row in rows if isinstance(row, dict) and isinstance(row.get("title"), str))
        return TextNormalizer.fold("\n".join(words))

    def _build_stored_exchange(self, exchange: AssistantSavedExchange) -> dict[str, Any]:
        """An exchange as the table keeps it; an answer too heavy is refused."""
        if len(json.dumps(exchange.answer, ensure_ascii=False).encode()) > self.ANSWER_MAXIMUM_BYTES:
            raise AssistantConversationError(self.HEAVY_ANSWER_REFUSAL)
        return {"question": exchange.question, "answer": exchange.answer}


module_assistant_conversations: ModuleAssistantConversations = ModuleAssistantConversations()
