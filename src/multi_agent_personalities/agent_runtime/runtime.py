"""Generate one validated in-character conversation message."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from jinja2 import Environment, StrictUndefined

from multi_agent_personalities.agent_runtime.system_prompt import (
    build_system_prompt,
)
from multi_agent_personalities.agent_runtime.scenario_context import render_scenario_context
from multi_agent_personalities.agent_runtime.behavioral_amplification import render_behavioral_amplification
from multi_agent_personalities.prompt_variants import validate_prompt_variant
from multi_agent_personalities.llm.base import LLMProvider
from multi_agent_personalities.models.message import Message
from multi_agent_personalities.models.persona import Persona
from multi_agent_personalities.models.model_selection import ModelSelection
from multi_agent_personalities.models.scenario import ParticipantInformation
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_PROMPT_DIRECTORY = _PROJECT_ROOT / "prompts"
_REPLY_PROMPT_PATH = _PROMPT_DIRECTORY / "agent_reply.md"


def _require_non_empty(value: str, field_name: str) -> None:
    """Require a non-empty string for a runtime identifier or topic."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must not be empty")


def _validate_history(
    history: Sequence[Message],
    *,
    run_id: str,
    turn_index: int,
) -> None:
    """Require every previous turn exactly once in chronological order."""
    for message in history:
        if message.run_id != run_id:
            raise ValueError(
                "history messages must belong to the requested run_id"
            )

    actual_indexes = [message.turn_index for message in history]
    if len(actual_indexes) != len(set(actual_indexes)):
        raise ValueError("history contains duplicate turn indexes")

    expected_indexes = list(range(turn_index))
    if actual_indexes != expected_indexes:
        raise ValueError(
            "history must contain every previous turn in chronological order"
        )


def _format_history(history: Sequence[Message]) -> str:
    """Format ordered history without changing its text or supplied order."""
    if not history:
        return "No previous messages."
    return "\n".join(
        f"[Turn {message.turn_index}] {message.speaker_name}: {message.text}"
        for message in history
    )


def _build_reply_prompt(
    *,
    persona: Persona,
    topic: str,
    history: Sequence[Message],
    prompt_variant: str = "baseline_v1",
    _prompt_directory: Path | None = None,
) -> str:
    """Resolve the versioned reply prompt using existing persona rendering."""
    validate_prompt_variant(prompt_variant)
    directory = _PROMPT_DIRECTORY if _prompt_directory is None else _prompt_directory
    if prompt_variant in ("dialogue_v2", "dialogue_v3"):
        identity = build_system_prompt(persona, directory).strip()
        policy = (
            directory / f"conversation/dialogue_policy_{prompt_variant[-2:]}.md"
        ).read_text(encoding="utf-8").strip()
        source = (
            directory / f"conversation/dialogue_turn_{prompt_variant[-2:]}.md"
        ).read_text(encoding="utf-8")
        # Only repository-owned source is compiled. Runtime content is data,
        # so braces and template syntax in topic/history stay literal.
        environment = Environment(undefined=StrictUndefined, autoescape=False)
        turn = environment.from_string(source).render(
            topic=topic, conversation_history=_format_history(history),
        ).strip()
        sections = ("## Persona profile\n\n" + identity, policy, turn)
        return "\n\n".join(sections) + "\n"

    reply_path = _REPLY_PROMPT_PATH if _prompt_directory is None else directory / "agent_reply.md"
    if not reply_path.is_file():
        raise FileNotFoundError(
            f"Agent reply prompt file not found: {reply_path}"
        )

    template = reply_path.read_text(encoding="utf-8")
    replacements = {
        "{persona_profile}": build_system_prompt(
            persona,
            directory,
        ).strip(),
        "{topic}": topic,
        "{conversation_history}": _format_history(history),
    }
    prompt = template
    for placeholder, value in replacements.items():
        if placeholder not in prompt:
            raise ValueError(
                f"Missing placeholder in agent reply prompt: {placeholder}"
            )
        prompt = prompt.replace(placeholder, value)
    return prompt.strip() + "\n"


def generate_reply(
    *,
    persona: Persona,
    history: Sequence[Message],
    topic: str,
    run_id: str,
    turn_index: int,
    provider: LLMProvider,
    provider_name: str,
    model_name: str | None = None,
    model_selection: ModelSelection | None = None,
    timestamp: datetime | None = None,
    task_name: str = "agent_reply",
    prompt_variant: str = "baseline_v1",
    scenario_context: ParticipantInformation | None = None,
    behavioral_profile: BehavioralProfile | None = None,
    _prompt_directory: Path | None = None,
) -> Message:
    """Generate exactly one message for a caller-selected persona and turn."""
    validate_prompt_variant(prompt_variant)
    _require_non_empty(topic, "topic")
    _require_non_empty(run_id, "run_id")
    _require_non_empty(provider_name, "provider_name")
    _require_non_empty(task_name, "task_name")
    fusion = model_selection is not None and model_selection.mode == "fusion"
    if model_selection is not None:
        expected_model = model_selection.requested_model if not fusion else None
        if provider_name != "copilot" or model_name != expected_model:
            raise ValueError("declared model/provider must agree with selection policy")
    if turn_index < 0:
        raise ValueError("turn_index must be greater than or equal to zero")
    _validate_history(history, run_id=run_id, turn_index=turn_index)

    created_at = timestamp or datetime.now(timezone.utc)
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")

    resolved_prompt = _build_reply_prompt(
        persona=persona,
        topic=topic,
        history=history,
        prompt_variant=prompt_variant,
        _prompt_directory=_prompt_directory,
    )
    if scenario_context is not None:
        # Render separately after the historical prompt is complete. Scenario
        # data cannot become placeholders in any dialogue template.
        extension = render_scenario_context(
            scenario_context, participant_id=persona.character_id,
            **({"template_directory": _prompt_directory} if _prompt_directory is not None else {}),
        )
        resolved_prompt += "\n" + extension
    if behavioral_profile is not None:
        # Preserve the complete legacy prompt, including any scenario policy,
        # before adding this independent, operational-only extension.
        resolved_prompt += "\n" + render_behavioral_amplification(
            behavioral_profile, character_id=persona.character_id,
            **({"template_directory": _prompt_directory} if _prompt_directory is not None else {}),
        )
    result = provider.generate(
        resolved_prompt,
        task_name=task_name,
    )
    if provider_name != result.metadata.provider:
        raise ValueError(
            "declared provider does not match generation metadata provider"
        )
    reported_model = result.metadata.model
    if fusion and result.metadata.model_selection != model_selection:
        raise ValueError("generation selection policy does not match Fusion configuration")
    if result.metadata.model_selection is not None and result.metadata.model_selection != model_selection:
        # Legacy fixed callers can use a provider with an equivalent request.
        if (model_selection is not None or result.metadata.model_selection.mode != "fixed"
                or result.metadata.model_selection.requested_model != model_name):
            raise ValueError("generation selection policy does not match declared configuration")
    if (
        reported_model is not None
        and model_name is not None
        and reported_model != model_name
    ):
        raise ValueError(
            "declared model does not match generation metadata model"
        )
    resolved_model = reported_model if fusion or reported_model is not None else model_name

    return Message(
        message_id=f"{run_id}_message_{turn_index:04d}",
        run_id=run_id,
        turn_index=turn_index,
        speaker_character_id=persona.character_id,
        speaker_name=persona.display_name,
        text=result.text,
        provider=result.metadata.provider,
        model=resolved_model,
        generation_metadata=result.metadata,
        timestamp=created_at,
        error=None,
    )
