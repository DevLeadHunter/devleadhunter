"""The conversations with a module's assistant are kept for their owner, listed by day and found again by their words."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from api.v1.routes.module_assistant import router as module_assistant_router
from core.database import get_db
from models.module_assistant_conversation import ModuleAssistantConversation
from models.user import User
from schemas.module_assistant import AssistantAction, AssistantRow, AssistantSavedExchange
from services.auth_service import get_current_user
from services.module_assistant_conversations import (
    AssistantConversationError,
    ModuleAssistantConversations,
    module_assistant_conversations,
)
from services.module_assistant_engine import AssistantToolResult, ModuleAssistantEngine

_CONVERSATIONS = "/module-assistant/site-care/conversations"
_MONDAY_MORNING_IN_PARIS: datetime = datetime(2026, 12, 7, 8, 0)


@pytest.fixture
def owner(db: Session) -> User:
    """The owner of the conversations."""
    user = User(name="Camille Martin", email="owner@example.com", hashed_password="x", role="USER")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def client(db: Session, owner: User) -> TestClient:
    """The conversations' router, as the owner."""
    application = FastAPI()
    application.include_router(module_assistant_router)
    application.dependency_overrides[get_db] = lambda: db
    application.dependency_overrides[get_current_user] = lambda: owner
    return TestClient(application)


def _exchange(question: str, text: str = "Voici.") -> dict[str, Any]:
    return {"question": question, "answer": {"text": text, "cards": [{"id": 3}], "next_questions": []}}


def _kept_conversation(
    db: Session, user_id: int, question: str, answered_at: datetime, module_key: str = "site-care"
) -> ModuleAssistantConversation:
    return module_assistant_conversations.start(
        db, user_id, module_key, AssistantSavedExchange.model_validate(_exchange(question)), now=answered_at
    )


class TestKeeping:
    def test_a_conversation_is_kept_from_its_first_question_and_drawn_again_as_it_was(self, client: TestClient) -> None:
        started = client.post(_CONVERSATIONS, json=_exchange("  Écris à 10 sites piratés  "))

        assert started.status_code == 201
        conversation_id: int = started.json()["id"]
        assert started.json()["title"] == "Écris à 10 sites piratés"

        client.post(
            f"{_CONVERSATIONS}/{conversation_id}/exchanges", json=_exchange("Et les sites pas à jour ?", "214.")
        )

        reopened = client.get(f"{_CONVERSATIONS}/{conversation_id}").json()
        assert [exchange["question"] for exchange in reopened["exchanges"]] == [
            "Écris à 10 sites piratés",
            "Et les sites pas à jour ?",
        ]
        assert reopened["exchanges"][0]["answer"]["cards"] == [{"id": 3}]
        assert reopened["exchanges"][1]["answer"]["text"] == "214."

    def test_a_question_made_only_of_spaces_is_refused(self, client: TestClient) -> None:
        refused = client.post(_CONVERSATIONS, json=_exchange("   "))

        assert refused.status_code == 422
        assert client.get(_CONVERSATIONS).json() == {"groups": []}

    def test_a_conversation_belongs_to_its_owner_and_to_its_module(
        self, client: TestClient, db: Session, owner: User
    ) -> None:
        someone_else = User(name="Alix Roche", email="alix@example.com", hashed_password="x", role="USER")
        db.add(someone_else)
        db.commit()
        of_someone_else = _kept_conversation(db, someone_else.id, "Qui a ouvert son mail ?", _MONDAY_MORNING_IN_PARIS)
        of_another_module = _kept_conversation(
            db, owner.id, "Les missions de la semaine", _MONDAY_MORNING_IN_PARIS, module_key="missions"
        )

        assert client.get(f"{_CONVERSATIONS}/{of_someone_else.id}").status_code == 404
        assert client.get(f"{_CONVERSATIONS}/{of_another_module.id}").status_code == 404
        assert (
            client.post(f"{_CONVERSATIONS}/{of_someone_else.id}/exchanges", json=_exchange("Et ?")).status_code == 404
        )
        assert client.get(_CONVERSATIONS).json() == {"groups": []}

    def test_a_conversation_too_long_or_an_answer_too_heavy_is_refused(self, db: Session, owner: User) -> None:
        conversation = _kept_conversation(db, owner.id, "Combien de sites ?", _MONDAY_MORNING_IN_PARIS)
        conversation.exchanges = [_exchange("Combien de sites ?")] * ModuleAssistantConversations.EXCHANGES_KEPT
        db.commit()
        one_more = AssistantSavedExchange.model_validate(_exchange("Et encore ?"))
        too_heavy = AssistantSavedExchange.model_validate(
            _exchange("Tout", "x" * (ModuleAssistantConversations.ANSWER_MAXIMUM_BYTES + 1))
        )

        with pytest.raises(AssistantConversationError, match="trop longue"):
            module_assistant_conversations.add_exchange(db, conversation, one_more)
        with pytest.raises(AssistantConversationError, match="trop lourde"):
            module_assistant_conversations.start(db, owner.id, "site-care", too_heavy)


class TestList:
    def test_the_conversations_come_by_day_the_latest_first(self, db: Session, owner: User) -> None:
        _kept_conversation(db, owner.id, "Les sites piratés sans adresse e-mail", datetime(2026, 11, 10, 9, 0))
        _kept_conversation(db, owner.id, "Combien de sites par type de souci ?", datetime(2026, 11, 27, 9, 0))
        _kept_conversation(db, owner.id, "Qui a ouvert son mail ?", datetime(2026, 12, 3, 9, 0))
        _kept_conversation(db, owner.id, "Contacte 10 sites piratés", datetime(2026, 12, 3, 20, 14))
        _kept_conversation(db, owner.id, "Les sites pas à jour", datetime(2026, 12, 6, 17, 0))
        _kept_conversation(db, owner.id, "Écris à 10 sites piratés", datetime(2026, 12, 7, 7, 30))

        listed = module_assistant_conversations.list_by_day(db, owner.id, "site-care", now=_MONDAY_MORNING_IN_PARIS)

        assert [(group.label, [line.title for line in group.conversations]) for group in listed.groups] == [
            ("Aujourd’hui", ["Écris à 10 sites piratés"]),
            ("Hier", ["Les sites pas à jour"]),
            ("Jeudi 3 décembre", ["Contacte 10 sites piratés", "Qui a ouvert son mail ?"]),
            ("La semaine dernière", ["Combien de sites par type de souci ?"]),
            ("Novembre 2026", ["Les sites piratés sans adresse e-mail"]),
        ]

    def test_a_conversation_carried_on_comes_back_to_the_top(self, db: Session, owner: User) -> None:
        old = _kept_conversation(db, owner.id, "Qui a ouvert son mail ?", datetime(2026, 12, 3, 9, 0))
        _kept_conversation(db, owner.id, "Les sites pas à jour", datetime(2026, 12, 6, 17, 0))

        module_assistant_conversations.add_exchange(
            db, old, AssistantSavedExchange.model_validate(_exchange("Et depuis ?")), now=_MONDAY_MORNING_IN_PARIS
        )

        listed = module_assistant_conversations.list_by_day(db, owner.id, "site-care", now=_MONDAY_MORNING_IN_PARIS)
        assert [group.label for group in listed.groups] == ["Aujourd’hui", "Hier"]
        assert listed.groups[0].conversations[0].title == "Qui a ouvert son mail ?"

    def test_the_words_typed_narrow_the_list_whatever_their_case(
        self, client: TestClient, db: Session, owner: User
    ) -> None:
        _kept_conversation(db, owner.id, "Qui a ouvert son mail ?", datetime(2026, 12, 3, 9, 0))
        _kept_conversation(db, owner.id, "Écris à 10 sites piratés", datetime(2026, 12, 6, 17, 0))

        found = client.get(_CONVERSATIONS, params={"q": "PIRAT"}).json()

        assert [line["title"] for group in found["groups"] for line in group["conversations"]] == [
            "Écris à 10 sites piratés"
        ]
        assert client.get(_CONVERSATIONS, params={"q": "100%"}).json() == {"groups": []}

    def test_a_search_finds_a_later_question_an_answer_or_a_site_listed_accents_aside(
        self, client: TestClient, db: Session, owner: User
    ) -> None:
        carried_on = _kept_conversation(db, owner.id, "Qui a ouvert son mail ?", datetime(2026, 12, 3, 9, 0))
        _kept_conversation(db, owner.id, "Combien de sites par type de souci ?", datetime(2026, 12, 6, 17, 0))
        later_exchange: dict[str, Any] = _exchange("Écris aux sites pas à jour", "Voici les 8 sites pas à jour.")
        later_exchange["answer"]["rows"] = [
            {"title": "Paysages Le Goff", "fact": "PHP 7.4", "to": "/dashboard/site-care/sites/15"}
        ]
        module_assistant_conversations.add_exchange(
            db, carried_on, AssistantSavedExchange.model_validate(later_exchange), now=_MONDAY_MORNING_IN_PARIS
        )

        for words in ("ecris aux sites", "8 SITES PAS A JOUR", "le goff"):
            found = client.get(_CONVERSATIONS, params={"q": words}).json()
            assert [line["title"] for group in found["groups"] for line in group["conversations"]] == [
                "Qui a ouvert son mail ?"
            ], words

    def test_a_day_is_told_on_the_clock_of_france(self) -> None:
        just_before_midnight_in_paris: datetime = datetime(2026, 12, 6, 22, 59)
        just_after_midnight_in_paris: datetime = datetime(2026, 12, 6, 23, 1)

        assert (
            ModuleAssistantConversations.build_day_label(just_before_midnight_in_paris, _MONDAY_MORNING_IN_PARIS)
            == "Hier"
        )
        assert (
            ModuleAssistantConversations.build_day_label(just_after_midnight_in_paris, _MONDAY_MORNING_IN_PARIS)
            == "Aujourd’hui"
        )


class TestRowsOfAnAnswer:
    def test_the_lines_of_the_last_tool_that_gave_some_go_with_the_answer_even_with_emails_to_review(self) -> None:
        found = AssistantToolResult(
            facts={"nombre": 10},
            sentence="10 sites piratés.",
            rows=[AssistantRow(title="Boulangerie Kerloch", fact="Liens cachés", to="/dashboard/site-care/sites/3")],
            rest_label="et 9 autres",
            action=AssistantAction(
                label="Écrire les mails de ces 10 sites", to="/dashboard/site-care/assistant/writing"
            ),
        )
        counted = AssistantToolResult(facts={"nombre": 48}, sentence="48 sites.")

        outcome = ModuleAssistantEngine()._outcome(None, [], [found, counted], [], "Écris à 10 sites piratés", [])

        assert [row.title for row in outcome.rows] == ["Boulangerie Kerloch"]
        assert outcome.rest_label == "et 9 autres"
        assert outcome.action is not None and outcome.action.label == "Écrire les mails de ces 10 sites"
        assert outcome.text == "10 sites piratés. 48 sites."
