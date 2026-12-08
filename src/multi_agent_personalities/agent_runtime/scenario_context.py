"""Orthogonal, versioned scenario extension; accepts only a participant view."""

from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from jinja2 import Environment, StrictUndefined

from multi_agent_personalities.models.scenario import ParticipantInformation

PROMPT_DIRECTORY = Path(__file__).resolve().parents[3] / "prompts"
SCENARIO_CONTEXT_VERSION = "scenario_context_v1"
SCENARIO_POLICY_VERSION = "scenario_information_policy_v1"
CONTEXT_TEMPLATES = MappingProxyType({
    SCENARIO_CONTEXT_VERSION: "conversation/scenario_context_v1.j2",
})
INFORMATION_POLICIES = MappingProxyType({
    SCENARIO_POLICY_VERSION: "conversation/scenario_information_policy_v1.md",
})


def _sources(context_version: str, policy_version: str) -> tuple[str, str]:
    if context_version not in CONTEXT_TEMPLATES:
        raise ValueError(f"unsupported scenario context version: {context_version!r}")
    if policy_version not in INFORMATION_POLICIES:
        raise ValueError(f"unsupported scenario policy version: {policy_version!r}")
    return CONTEXT_TEMPLATES[context_version], INFORMATION_POLICIES[policy_version]


def scenario_context_sha256(
    *, context_version: str = SCENARIO_CONTEXT_VERSION,
    policy_version: str = SCENARIO_POLICY_VERSION,
    template_directory: Path = PROMPT_DIRECTORY,
) -> str:
    """Fingerprint ordered context-template and policy paths and raw UTF-8 bytes.

    This is independent of the dialogue fingerprint and excludes scenario data.
    Each path and file byte string is framed by its eight-byte big-endian length.
    """
    digest = sha256()
    for name in _sources(context_version, policy_version):
        for data in (name.encode("utf-8"), (template_directory / name).read_bytes()):
            digest.update(len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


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
