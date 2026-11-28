"""
Writes the email to a business from a module's brief, with Claude, under the owner's rules for a first message.

The rules are those of every message the owner sends (franc : qui écrit, ce qu'il a vu, ce qu'il propose, le prix,
comment dire non ; no dash, no exclamation, nothing invented). The module's own wording stands in whenever Claude is
off, fails, refuses, or writes what the checks reject: the owner always gets a draft to read again, never an error.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, ClassVar

import anthropic

from core.config import settings
from core.product_modules.notification_detail import ProspectEmailBrief, WrittenProspectEmail

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProspectEmailWriting:
    """
    The email the writer hands back.

    Attributes:
        email: The subject and the paragraphs.
        is_written_by_model: False when the module's own wording stands in.
    """

    email: WrittenProspectEmail
    is_written_by_model: bool


class ProspectEmailWriter:
    """Turns a module's brief into a first email, written by Claude and checked before it is shown."""

    MAXIMUM_OUTPUT_TOKENS: ClassVar[int] = 8000
    REQUEST_TIMEOUT_SECONDS: ClassVar[float] = 90.0
    REFUSAL_FALLBACK_BETA: ClassVar[str] = "server-side-fallback-2026-07-01"
    MAXIMUM_WORDS: ClassVar[int] = 150
    MAXIMUM_SUBJECT_LENGTH: ClassVar[int] = 90
    GREETING: ClassVar[str] = "Bonjour,"
    FAREWELL: ClassVar[str] = "Bonne journée,"
    EMAIL_FORMAT: ClassVar[dict[str, object]] = {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "paragraphs": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["subject", "paragraphs"],
            "additionalProperties": False,
        },
    }
    RULES: ClassVar[str] = (
        "Tu écris, à la place d’un indépendant, le premier mail qu’il envoie à une entreprise qu’il ne connaît pas. "
        "Il relit ton mail avant de l’envoyer, sous son nom. Le but : la convaincre de lui répondre.\n\n"
        "Ce que le mail dit, franchement et sans rien laisser deviner :\n"
        "- qui écrit (son nom et ce qu’il fait, en une phrase) ;\n"
        "- ce qu’il a vu ou lu, avec les faits donnés et rien d’autre ;\n"
        "- quand les faits parlent d’un problème, ce qu’il peut coûter à l’entreprise si rien n’est fait, avec ce que "
        "les faits en disent ; jamais une phrase qui le minimise (« vos visiteurs ne voient rien », « ce n’est pas "
        "grave », « rien d’urgent ») ;\n"
        "- ce qu’il fait pour elle et ce qu’elle y gagne ;\n"
        "- le prix quand il est donné, recopié tel quel : jamais « environ », « à partir de », « ≈ » ni une autre "
        "somme ;\n"
        "- comment dire non : une phrase simple qui dit qu’une réponse négative suffit et qu’il ne relancera pas.\n\n"
        "Le ton :\n"
        "- vouvoiement, première personne, phrases courtes, mots de tous les jours ; un terme technique est expliqué "
        "en mots simples ;\n"
        "- direct et poli, sans flatterie, sans formule creuse (« j’espère que vous allez bien », « je me permets »), "
        "sans pression ni urgence inventée ;\n"
        "- aucun tiret long ni demi-cadratin, aucun point d’exclamation, aucun émoji, aucune liste à puces ;\n"
        "- jamais d’auto-dévalorisation, jamais « Dernier message », jamais « même un non me va », jamais de prix "
        "baissé ou comparé.\n\n"
        "Tu n’inventes rien : ni chiffre, ni expérience, ni client, ni délai, ni garantie, ni détail sur l’entreprise "
        "que les faits ne donnent pas.\n\n"
        "La forme :\n"
        "- le premier paragraphe est exactement « Bonjour, » ; le dernier est exactement « Bonne journée, » ; la "
        "signature est ajoutée après, ne l’écris pas ;\n"
        "- entre les deux, deux ou trois paragraphes courts, 60 à 110 mots en tout : chaque phrase sert à "
        "convaincre, aucune ne redit une autre ;\n"
        "- l’objet est court (60 caractères au plus), concret, sans « Re: », sans majuscules partout.\n\n"
        "Tu réponds par un objet JSON : « subject » (l’objet) et « paragraphs » (les paragraphes, dans l’ordre)."
    )

    def __init__(self) -> None:
        self._client: anthropic.AsyncAnthropic | None = None

    @property
    def is_available(self) -> bool:
        """Whether the core holds a key to ask Claude."""
        return bool(settings.anthropic_api_key)

    async def write(self, brief: ProspectEmailBrief) -> ProspectEmailWriting:
        """
        Write the email a brief describes.

        Args:
            brief: What the email must say, from the module.

        Returns:
            Claude's email once checked, or the module's own wording when Claude is off, fails or is refused.
        """
        if not self.is_available:
            return ProspectEmailWriting(email=brief.fallback, is_written_by_model=False)
        response: Any | None = await self._ask_claude(brief)
        written: WrittenProspectEmail | None = self._checked_email(response, brief) if response is not None else None
        if written is None:
            return ProspectEmailWriting(email=brief.fallback, is_written_by_model=False)
        return ProspectEmailWriting(email=written, is_written_by_model=True)

    @staticmethod
    def brief_message(brief: ProspectEmailBrief) -> str:
        """
        The brief as the message Claude reads.

        Args:
            brief: What the email must say.

        Returns:
            The purpose, who writes, to whom, the facts, the offer and the link, then the instructions.
        """
        known: dict[str, object] = {
            "pourquoi il écrit": brief.purpose,
            "qui écrit": {
                "nom": brief.sender.name,
                "ce qu’il fait": brief.sender.presentation,
                "son site": brief.sender.website,
            },
            "à qui": brief.recipient_name,
            "faits": brief.facts,
            "prix à donner": brief.offer,
            "page à donner dans le mail": brief.link_url,
        }
        instructions: str = "\n".join(f"- {instruction}" for instruction in brief.instructions)
        return (
            f"Ce que l’on sait, et rien d’autre :\n{json.dumps(known, ensure_ascii=False, indent=1)}\n\n"
            f"Ce que ce mail doit faire en plus des règles :\n{instructions}"
        )

    def _checked_email(self, response: Any, brief: ProspectEmailBrief) -> WrittenProspectEmail | None:
        """
        Claude's email, its punctuation brought back to the rules, None when it cannot be shown as it is.

        Args:
            response: Claude's message.
            brief: The brief it answers (its price and its link must be in the email).

        Returns:
            The email, or None for a refusal, an answer that is not the JSON asked for, or an email the checks reject.
        """
        if getattr(response, "stop_reason", None) not in ("end_turn", "stop_sequence"):
            return None
        text: str | None = next((block.text for block in response.content if block.type == "text"), None)
        if text is None:
            return None
        try:
            answer: object = json.loads(text)
        except json.JSONDecodeError:
            return None
        if not isinstance(answer, dict):
            return None
        subject: object = answer.get("subject")  # pyright: ignore[reportUnknownMemberType]
        raw_paragraphs: object = answer.get("paragraphs")  # pyright: ignore[reportUnknownMemberType]
        if not isinstance(subject, str) or not isinstance(raw_paragraphs, list):
            return None
        paragraphs: list[str] = [
            self._plain(paragraph)
            for paragraph in raw_paragraphs  # pyright: ignore[reportUnknownVariableType]
            if isinstance(paragraph, str) and paragraph.strip()
        ]
        clean_subject: str = self._plain(subject).rstrip(".")
        if not clean_subject or len(clean_subject) > self.MAXIMUM_SUBJECT_LENGTH or len(paragraphs) < 3:
            return None
        if not self._is_short_line_starting(paragraphs[0], "Bonjour") or not self._is_short_line_starting(
            paragraphs[-1], "Bonne journée"
        ):
            return None
        paragraphs = [self.GREETING, *paragraphs[1:-1], self.FAREWELL]
        body: str = " ".join(paragraphs)
        if len(body.split()) > self.MAXIMUM_WORDS:
            return None
        if brief.offer and not self._states_the_prices_of(brief.offer, body):
            return None
        if brief.link_url and brief.link_url not in body:
            return None
        return WrittenProspectEmail(subject=clean_subject, paragraphs=paragraphs)

    @staticmethod
    def _plain(text: str) -> str:
        """A text with the punctuation the rules forbid replaced: dashes become commas, exclamations full stops."""
        without_dashes: str = re.sub(r"\s*[—–]\s*", ", ", text.strip())
        return re.sub(r"\s*!+(?=\s|$)", ".", without_dashes)

    @staticmethod
    def _is_short_line_starting(paragraph: str, opening: str) -> bool:
        """Whether a paragraph is the short greeting or farewell line it should be (« Bonjour, », « Bonne journée, »)."""
        return paragraph.startswith(opening) and len(paragraph) <= len(opening) + 12

    @staticmethod
    def _states_the_prices_of(offer: str, body: str) -> bool:
        """Whether every amount of the offer is written in the body as it is (« 390 € »)."""
        amounts: list[str] = re.findall(r"\d[\d\s.,]*\s?€", offer)
        normalized_body: str = body.replace(" ", " ").replace(" ", " ")
        return all(amount.replace(" ", " ").replace(" ", " ") in normalized_body for amount in amounts)

    async def _ask_claude(self, brief: ProspectEmailBrief) -> Any | None:
        """
        One request to Claude.

        Args:
            brief: What the email must say.

        Returns:
            Claude's message, None when the call failed (the reason is logged).
        """
        try:
            return await self._create_message(
                model=settings.notification_email_model,
                max_tokens=self.MAXIMUM_OUTPUT_TOKENS,
                betas=[self.REFUSAL_FALLBACK_BETA],
                fallbacks="default",
                system=self.RULES,
                output_config={"effort": settings.notification_email_effort, "format": self.EMAIL_FORMAT},
                messages=[{"role": "user", "content": self.brief_message(brief)}],
            )
        except anthropic.RateLimitError:
            logger.warning("[ProspectEmailWriter] Claude rate limit reached")
        except anthropic.APIStatusError as error:
            logger.warning("[ProspectEmailWriter] Claude answered %s: %s", error.status_code, error.message)
        except anthropic.APIConnectionError:
            logger.warning("[ProspectEmailWriter] Claude could not be reached", exc_info=True)
        return None

    async def _create_message(self, **request: Any) -> Any:
        """Send one request to the Messages API (the seam the tests replace)."""
        if self._client is None:
            self._client = anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key, timeout=self.REQUEST_TIMEOUT_SECONDS
            )
        return await self._client.beta.messages.create(**request)


prospect_email_writer = ProspectEmailWriter()
