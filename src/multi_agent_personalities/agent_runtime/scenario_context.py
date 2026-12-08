"""Orthogonal, versioned scenario extension; accepts only a participant view."""

from pathlib import Path

from jinja2 import Environment, StrictUndefined

from multi_agent_personalities.models.scenario import ParticipantInformation
from multi_agent_personalities.scenario_prompt_sources import (
    PROMPT_DIRECTORY, SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION,
    CONTEXT_TEMPLATES, INFORMATION_POLICIES, _sources, scenario_context_sha256,
)


def render_scenario_context(
    context: ParticipantInformation, *, participant_id: str,
    template_directory: Path = PROMPT_DIRECTORY,
) -> str:
    """Render the current extension with literal data and enforce view ownership."""
    if not isinstance(context, ParticipantInformation):
        raise ValueError("scenario_context must be a ParticipantInformation view")
    if context.participant_id != participant_id:
        raise ValueError("scenario_context participant ID must match the generating character")
    template_name, policy_name = _sources(SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION)
    # Only repository-owned text is compiled. Inserted evidence is never rendered
    # again, and this renderer has no loader for includes or evaluation files.
    environment = Environment(undefined=StrictUndefined, autoescape=False)
    template = (template_directory / template_name).read_text(encoding="utf-8")
    rendered = environment.from_string(template).render(context=context).strip()
    policy = (template_directory / policy_name).read_text(encoding="utf-8").strip()
    return rendered + "\n\n" + policy + "\n"
