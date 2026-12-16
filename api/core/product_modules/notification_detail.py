"""
What a product module tells of one of its notifications, for the page that opens when the owner taps it.

A notification of a module is about one or several cases (a site found hacked, the missions a pass found). The
module describes each case in plain words — a summary, the facts, the evidence, the site to photograph — and says
whether an email can leave for it. The core photographs the sites, writes the email with Claude from the brief the
module hands over, and leaves the sending to the module, whose rules (« ne plus contacter », the lock between
modules, its own records) apply as for any message it sends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class NotificationActionError(Exception):
    """An action on a notification's case cannot be done; the message is in French, ready to be shown."""


@dataclass(frozen=True)
class StoredNotification:
    """
    A stored notification, as a module reads it to describe it.

    Attributes:
        id: Its identifier.
        user_id: The owner it went to.
        category: The module key it was raised under.
        title: Its title.
        body: Its body, the module's tag included.
        url: The dashboard link it carried.
        payload: What the module said it is about when it raised it; empty for a notification raised before.
        created_at: When it was raised (naive UTC).
        emails_written_at: When the email kept for each of its cases was written (naive UTC), by case key; a case
            without a kept email has none.
    """

    id: int
    user_id: int
    category: str
    title: str
    body: str
    url: str
    payload: dict[str, Any]
    created_at: datetime
    emails_written_at: dict[str, datetime] = field(default_factory=dict)


@dataclass(frozen=True)
class NotificationTag:
    """
    The label that names a case at a glance (« Site piraté »).

    Attributes:
        label: The words.
        tone: Its colour: ``red``, ``amber``, ``blue``, ``green`` or ``neutral``.
    """

    label: str
    tone: str


@dataclass(frozen=True)
class NotificationFact:
    """
    One line of a case's facts (« Adresse e-mail » : « contact@… »).

    Attributes:
        label: What the line is.
        value: Its value.
    """

    label: str
    value: str


@dataclass(frozen=True)
class NotificationLink:
    """
    A link of a case: the site, the ad.

    Attributes:
        label: The words of the link.
        url: Where it leads, outside the dashboard.
    """

    label: str
    url: str


@dataclass(frozen=True)
class NotificationEvidence:
    """
    What proves the case, line by line (the hidden links found on a page).

    Attributes:
        title: What the lines are.
        items: The lines.
    """

    title: str
    items: list[str]


@dataclass(frozen=True)
class NotificationProblemView:
    """
    A photograph of the problem itself, for a problem a plain photograph of the site does not show (hidden links).

    Attributes:
        label: What the photograph shows (« Ce qui est caché dans la page d’accueil »). It names the problem: a
            photograph kept under another label is taken again.
        data: What the module needs to build the page to photograph, which only it reads.
    """

    label: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NotificationProblemPhotograph:
    """
    A photograph the core took of a case's problem, which a module may show elsewhere (the page sent to a business).

    Attributes:
        url: The top of the photographed page.
        full_url: The whole page, None when only the top is kept.
        taken_at: When it was taken (naive UTC).
        label: What it shows, as the module named the problem when it was taken; None when no name was kept.
    """

    url: str
    full_url: str | None
    taken_at: datetime
    label: str | None = None


@dataclass(frozen=True)
class NotificationEmailAction:
    """
    Whether an email can leave for a case.

    Attributes:
        recipient_email: The address it would go to, None when none is known.
        refusal: Why no email can leave (none known, already written, asked not to be contacted), None when it can.
        sent_label: When the business was already written to: what left and when; the case then offers no button.
    """

    recipient_email: str | None
    refusal: str | None = None
    sent_label: str | None = None


@dataclass(frozen=True)
class NotificationCase:
    """
    One case of a notification, described for the owner to understand it at a glance.

    Attributes:
        key: Stable within the notification (« site-2319 »), the address of the case's actions.
        title: The business or the ad.
        subtitle: Its trade and town, its site and budget.
        tag: What happened, as a label.
        summary: What happened, in one to three sentences.
        facts: The facts that matter to decide.
        links: The pages outside the dashboard to look at.
        evidence: What proves the case.
        website_url: The site the core photographs (on a computer and on a phone), None when there is none.
        problem_view: The photograph of the problem itself, on a page the module builds; None when the site's own
            photographs show it.
        open_url: The module's page of the case, inside the dashboard.
        email: Whether an email can leave for the case, None when the case offers none.
    """

    key: str
    title: str
    summary: str
    subtitle: str | None = None
    tag: NotificationTag | None = None
    facts: list[NotificationFact] = field(default_factory=list)
    links: list[NotificationLink] = field(default_factory=list)
    evidence: list[NotificationEvidence] = field(default_factory=list)
    website_url: str | None = None
    problem_view: NotificationProblemView | None = None
    open_url: str | None = None
    email: NotificationEmailAction | None = None


@dataclass(frozen=True)
class NotificationDetail:
    """
    What a module tells of one of its notifications.

    Attributes:
        cases: The cases, in the order the page shows them.
        open_url: Where the page's main button leads inside the dashboard, None for the notification's own link.
        open_label: The words of that button (« Voir les missions »), None for « Ouvrir ».
        payload: What the notification turned out to be about, when the module had to work it out (a notification
            raised before it said so): the core stores it, so the cases stay the same on the next opening.
    """

    cases: list[NotificationCase]
    open_url: str | None = None
    open_label: str | None = None
    payload: dict[str, Any] | None = None


@dataclass(frozen=True)
class ProspectEmailSender:
    """
    Who writes the email.

    Attributes:
        name: The owner's name, as he signs.
        presentation: What he does, in a few words (« développeur web à Rennes »).
        website: His own site, None when he has none.
    """

    name: str
    presentation: str
    website: str | None = None


@dataclass(frozen=True)
class WrittenProspectEmail:
    """
    An email ready to be read again.

    Attributes:
        subject: Its subject.
        paragraphs: Its paragraphs, from « Bonjour, » to « Bonne journée, », the signature left to the sending.
    """

    subject: str
    paragraphs: list[str]

    @property
    def body(self) -> str:
        """The paragraphs as one text, a blank line between two."""
        return "\n\n".join(self.paragraphs)


@dataclass(frozen=True)
class ProspectEmailBrief:
    """
    What the email to a business must say, handed by the module to the core's writer.

    Attributes:
        purpose: Why the owner writes, in one sentence (« prévenir l'entreprise d'un problème trouvé sur son site »).
        recipient_name: The business.
        sender: Who writes.
        facts: What the owner knows and the email may use, nothing else.
        instructions: What this kind of email must do beyond the shared rules.
        offer: The price, said as the email must say it, None when there is none to give.
        link_url: A page the email must give, None when none.
        fallback: The module's own wording, sent to the owner when the writer is off or fails.
    """

    purpose: str
    recipient_name: str
    sender: ProspectEmailSender
    facts: list[str]
    instructions: list[str]
    fallback: WrittenProspectEmail
    offer: str | None = None
    link_url: str | None = None


@dataclass(frozen=True)
class NotificationEmailRequest:
    """
    The email a case asks for: who receives it and what it must say.

    Attributes:
        recipient_email: Where it goes.
        recipient_name: Who receives it.
        brief: What it must say, for the core's writer.
    """

    recipient_email: str
    recipient_name: str
    brief: ProspectEmailBrief


@dataclass(frozen=True)
class NotificationEmailDraft:
    """
    The email a case asks for, written and ready to be read again.

    Attributes:
        recipient_email: Where it goes.
        recipient_name: Who receives it.
        subject: Its subject.
        body: Its text, paragraphs separated by a blank line, without the signature.
        is_written_by_model: False when the module's own wording stands in (the writer was off or failed).
    """

    recipient_email: str
    recipient_name: str
    subject: str
    body: str
    is_written_by_model: bool
