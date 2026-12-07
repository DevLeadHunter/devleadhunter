"""A conversation an owner had with a product module's assistant, kept so he finds it again on any device."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from core.clock import naive_utc_now
from core.database import Base


class ModuleAssistantConversation(Base):
    """
    One conversation with a module's assistant.

    Attributes:
        id: Primary key.
        user_id: The owner.
        module_key: The product module whose assistant answered.
        title: Its first question, the line the list of conversations shows.
        exchanges: Its questions with the answers the page drew, oldest first; an answer is kept as the module gave
            it, cards included, so opening the conversation again draws it without asking anything.
        search_text: Its questions, the words of its answers and the names they listed, in lower case and
            without accents: what a search of the list looks in.
        created_at: When its first question was answered (naive UTC).
        updated_at: When its latest question was answered (naive UTC).
    """

    __tablename__ = "module_assistant_conversations"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    exchanges: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    search_text: Mapped[str] = mapped_column(Text().with_variant(MEDIUMTEXT, "mysql"), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(default=naive_utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=naive_utc_now, nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<ModuleAssistantConversation id={self.id} user_id={self.user_id} module_key={self.module_key}>"
