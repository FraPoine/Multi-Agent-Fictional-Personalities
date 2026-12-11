"""Immutable runtime binding between persona identity and generation provider."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from multi_agent_personalities.agent_runtime import generate_reply
from multi_agent_personalities.llm.base import LLMProvider
from multi_agent_personalities.models import Message, Persona
from multi_agent_personalities.models.model_selection import ModelSelection
from multi_agent_personalities.models.scenario import ParticipantInformation
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile


@dataclass(frozen=True)
class ConversationParticipant:
    """Bind one persona to its provider and declared run-level metadata."""

    persona: Persona
    provider: LLMProvider
    provider_name: str
    model_name: str | None = None
    model_selection: ModelSelection | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.provider_name, str) or not self.provider_name.strip():
            raise ValueError("provider_name must not be empty")
        if self.model_name is not None and (
            not isinstance(self.model_name, str) or not self.model_name.strip()
        ):
            raise ValueError("model_name must not be empty when provided")
        if self.model_selection is not None:
            if self.provider_name != "copilot":
                raise ValueError("explicit model selection requires Copilot")
            expected_model = (self.model_selection.requested_model
                              if self.model_selection.mode == "fixed" else None)
            if self.model_name != expected_model:
                raise ValueError("model_name must agree with model selection policy")

    @property
    def character_id(self) -> str:
        """Return the stable identity owned by the bound persona."""

        return self.persona.character_id

    @property
    def display_name(self) -> str:
        """Return the display identity owned by the bound persona."""

        return self.persona.display_name


def generate_participant_reply(
    *,
    participant: ConversationParticipant,
    history: Sequence[Message],
    topic: str,
    run_id: str,
    turn_index: int,
    timestamp: datetime,
    prompt_variant: str = "baseline_v1",
    scenario_context: ParticipantInformation | None = None,
    behavioral_profile: BehavioralProfile | None = None,
    _prompt_directory: Path | None = None,
) -> Message:
    """Delegate one reply using one participant's inseparable binding."""

    return generate_reply(
        persona=participant.persona,
        history=history,
        topic=topic,
        run_id=run_id,
        turn_index=turn_index,
        provider=participant.provider,
        provider_name=participant.provider_name,
        model_name=participant.model_name,
        model_selection=participant.model_selection,
        timestamp=timestamp,
        prompt_variant=prompt_variant,
        scenario_context=scenario_context,
        behavioral_profile=behavioral_profile,
        **({"_prompt_directory": _prompt_directory} if _prompt_directory is not None else {}),
    )
