"""Render a single character's conditional behavioral preferences as literal data."""

from pathlib import Path

from jinja2 import Environment, StrictUndefined

from multi_agent_personalities.behavioral_prompt_sources import (
    BEHAVIORAL_AMPLIFICATION_VERSION,
    PROMPT_DIRECTORY,
    amplification_template_name,
)
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile


# Explicit projection keeps operator metadata out even if a template changes.
_OPERATIONAL_FIELDS = (
    "activation_condition", "attention_priority", "preferred_behavior", "boundaries",
)


def render_behavioral_amplification(
    profile: BehavioralProfile, *, character_id: str,
    template_directory: Path = PROMPT_DIRECTORY,
) -> str:
    """Validate ownership and render only operational fields in authored order.

    No profile/Persona loading, source binding, activation classifier or provider
    call occurs here. Unchecked Pydantic construction is not a supported input.
    """
    if not isinstance(profile, BehavioralProfile):
        raise ValueError("behavioral_profile must be a BehavioralProfile")
    if profile.character_id != character_id:
        raise ValueError("behavioral_profile character ID must match the generating character")
    tendencies = tuple({field: getattr(tendency, field) for field in _OPERATIONAL_FIELDS}
                       for tendency in profile.tendencies)
    name = amplification_template_name(BEHAVIORAL_AMPLIFICATION_VERSION)
    source = (template_directory / name).read_text(encoding="utf-8")
    # Compile only the trusted source, with no includes/loader. Values are never
    # compiled again; neither the full profile nor its provenance is in context.
    environment = Environment(undefined=StrictUndefined, autoescape=False)
    return environment.from_string(source).render(tendencies=tendencies).strip() + "\n"
