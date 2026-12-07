"""
The conversations with a product module's assistant, kept for their owner.

A module answers the questions on its own route; these routes only keep what was asked and answered, so the owner
finds a conversation again on his phone as on his computer.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from core.database import get_db
from models.module_assistant_conversation import ModuleAssistantConversation
from models.user import User
from schemas.module_assistant import (
    AssistantConversationDetail,
    AssistantConversationList,
    AssistantSavedExchange,
)
from services.auth_service import get_current_active_user
from services.module_assistant_conversations import AssistantConversationError, module_assistant_conversations

router = APIRouter(prefix="/module-assistant", tags=["module-assistant"])

ModuleKey = Annotated[str, Path(pattern=r"^[a-z0-9-]{1,64}$")]


@router.get("/{module_key}/conversations", response_model=AssistantConversationList)
async def list_conversations(
    module_key: ModuleKey,
    q: Annotated[str | None, Query(max_length=120)] = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AssistantConversationList:
    """
    The owner's conversations with a module's assistant, by day, the latest first.

    ``q`` keeps those whose questions, answers or listed lines hold the words, whatever their case and accents.
    """
    return module_assistant_conversations.list_by_day(db, current_user.id, module_key, text=q)


@router.get("/{module_key}/conversations/{conversation_id}", response_model=AssistantConversationDetail)
async def get_conversation(
    module_key: ModuleKey,
    conversation_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AssistantConversationDetail:
    """One conversation with its questions and answers, ready to be drawn again; 404 when the owner has none."""
    return _build_conversation_detail(_get_owned_conversation(db, current_user, module_key, conversation_id))


@router.post(
    "/{module_key}/conversations", response_model=AssistantConversationDetail, status_code=status.HTTP_201_CREATED
)
async def start_conversation(
    module_key: ModuleKey,
    body: AssistantSavedExchange,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AssistantConversationDetail:
    """Keep a new conversation from its first question and answer; 413 when the answer is too heavy."""
    try:
        return _build_conversation_detail(module_assistant_conversations.start(db, current_user.id, module_key, body))
    except AssistantConversationError as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc


@router.post("/{module_key}/conversations/{conversation_id}/exchanges", response_model=AssistantConversationDetail)
async def add_exchange(
    module_key: ModuleKey,
    conversation_id: int,
    body: AssistantSavedExchange,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AssistantConversationDetail:
    """Keep one more question of a conversation with its answer; 413 when the conversation or the answer is too big."""
    conversation: ModuleAssistantConversation = _get_owned_conversation(db, current_user, module_key, conversation_id)
    try:
        return _build_conversation_detail(module_assistant_conversations.add_exchange(db, conversation, body))
    except AssistantConversationError as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc


def _get_owned_conversation(
    db: Session, current_user: User, module_key: str, conversation_id: int
) -> ModuleAssistantConversation:
    """The owner's conversation with that id for that module, else a 404."""
    conversation: ModuleAssistantConversation | None = module_assistant_conversations.get(
        db, current_user.id, module_key, conversation_id
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable.")
    return conversation


def _build_conversation_detail(conversation: ModuleAssistantConversation) -> AssistantConversationDetail:
    """Read a conversation's questions and answers back from its row."""
    return AssistantConversationDetail(
        id=conversation.id,
        title=conversation.title,
        exchanges=[AssistantSavedExchange.model_validate(exchange) for exchange in conversation.exchanges],
    )
