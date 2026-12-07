"""
The assistant of a product module: the question the owner asks, the parts of an answer every module shares, and the
conversations kept for the owner.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AssistantSuggestionTone = Literal["blue", "violet", "green", "amber", "red"]


class AssistantSuggestion(BaseModel):
    """
    A question the owner sends with one touch.

    Attributes:
        label: The question, as it is sent.
        tone: The colour of its icon tile.
        icon: Its icon (an ``i-lucide-…`` name).
    """

    label: str
    tone: AssistantSuggestionTone
    icon: str


class AssistantHome(BaseModel):
    """
    What the assistant shows before the first question.

    Attributes:
        lead: The sentence under the title.
        suggestions: The questions offered.
    """

    lead: str
    suggestions: list[AssistantSuggestion]


class AssistantPastExchange(BaseModel):
    """
    A question already asked in the conversation, with the answer it got.

    Attributes:
        question: The owner's words.
        answer: The answer in words, as the page showed it.
        context: What the tools read to write it, as the answer handed it to the page.
    """

    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(max_length=2000)
    context: str = Field(default="", max_length=4000)


class AssistantQuestion(BaseModel):
    """
    A question asked to the assistant.

    Attributes:
        question: The owner's words.
        history: The conversation so far, oldest first, so a follow-up question keeps its thread.
    """

    question: str = Field(min_length=1, max_length=500)
    history: list[AssistantPastExchange] = Field(default_factory=list[AssistantPastExchange], max_length=12)


class AssistantBar(BaseModel):
    """
    One bar of a chart.

    Attributes:
        label: What is counted.
        value: How many.
    """

    label: str
    value: int


class AssistantChart(BaseModel):
    """
    A chart of counts, largest first.

    Attributes:
        title: Its title.
        bars: Its bars.
    """

    title: str
    bars: list[AssistantBar]


class AssistantHighlight(BaseModel):
    """
    One thing to look at first, such as a reply received.

    Attributes:
        title: Who or what it is about.
        badge: Its state in a word.
        meta: The line under the title.
        text: What was said, None when there is nothing to quote.
        link_label: The label of its link.
        link_to: The page the link opens.
    """

    title: str
    badge: str
    meta: str
    text: str | None
    link_label: str
    link_to: str


class AssistantRow(BaseModel):
    """
    One line of a short list under an answer: a record of the module, and one fact about it.

    Attributes:
        title: Who or what it is.
        fact: The one thing to know about it.
        to: The page a touch opens.
    """

    title: str
    fact: str
    to: str


class AssistantAction(BaseModel):
    """
    What an answer offers to do next, on a page of the module.

    Attributes:
        label: The words of its button (« Écrire aux 10 plus récents »).
        to: The page a touch opens.
    """

    label: str
    to: str


class AssistantEmailReview(BaseModel):
    """
    Emails the assistant prepared, that the owner reads again one by one before any of them leaves.

    Attributes:
        label: What they are, in a few words (« 6 mails »).
        record_ids: The module's records an email is written for, in the order they are read.
    """

    label: str
    record_ids: list[int]


class AssistantAnswer(BaseModel):
    """
    The parts of an answer every module shares; a module adds its own cards.

    Attributes:
        text: The answer in a sentence or two, every figure read from the database.
        rows: The first records the answer is about, as lines; empty when it shows none.
        rest_label: What stands under the lines for the records not shown (« et 7 autres »), None when all are.
        action: What the answer offers to do next on a page of the module, None when it offers nothing.
        chart: A chart, None when the answer has none.
        highlight: One thing to look at first, None when there is none.
        email_review: Emails to read again before they leave, None when the answer prepared none.
        next_questions: Questions to carry on with.
        context: What the tools read, in short; the page sends it back with the next question and never shows it.
    """

    text: str
    rows: list[AssistantRow] = Field(default_factory=list[AssistantRow])
    rest_label: str | None = None
    action: AssistantAction | None = None
    chart: AssistantChart | None = None
    highlight: AssistantHighlight | None = None
    email_review: AssistantEmailReview | None = None
    next_questions: list[str] = Field(default_factory=list[str])
    context: str = ""


class AssistantSavedExchange(BaseModel):
    """
    A question of a conversation with the answer the page drew, as it is kept.

    Attributes:
        question: The owner's words.
        answer: The answer as the module gave it, its own cards included.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=500)
    answer: dict[str, Any]


class AssistantConversationLine(BaseModel):
    """
    One conversation in the list.

    Attributes:
        id: The conversation.
        title: Its first question.
    """

    id: int
    title: str


class AssistantConversationGroup(BaseModel):
    """
    The conversations of one day, or of one stretch of older days.

    Attributes:
        label: « Aujourd’hui », « Samedi 5 décembre », « La semaine dernière », « Novembre 2026 ».
        conversations: Its conversations, the latest first.
    """

    label: str
    conversations: list[AssistantConversationLine]


class AssistantConversationList(BaseModel):
    """
    The owner's conversations with a module's assistant.

    Attributes:
        groups: The conversations by day, the latest first.
    """

    groups: list[AssistantConversationGroup]


class AssistantConversationDetail(BaseModel):
    """
    One conversation, ready to be drawn again.

    Attributes:
        id: The conversation.
        title: Its first question.
        exchanges: Its questions and answers, oldest first.
    """

    id: int
    title: str
    exchanges: list[AssistantSavedExchange]
