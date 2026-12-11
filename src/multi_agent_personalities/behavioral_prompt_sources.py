"""Independent amplification source version and validated-content fingerprints."""

from hashlib import sha256
from pathlib import Path

from multi_agent_personalities.models.behavioral_profile import behavioral_profile_sha256
from multi_agent_personalities.behavioral_versions import (
    BEHAVIORAL_AMPLIFICATION_VERSION, AMPLIFICATION_TEMPLATES, amplification_template_name,
    TraitAmplification, validate_trait_amplification,
)

PROMPT_DIRECTORY = Path(__file__).resolve().parents[2] / "prompts"


def behavioral_template_sha256(
    *, version: str = BEHAVIORAL_AMPLIFICATION_VERSION,
    template_directory: Path = PROMPT_DIRECTORY,
) -> str:
    """Hash the relative path and raw template bytes with eight-byte length framing."""
    name = amplification_template_name(version)
    digest = sha256()
    for value in (name.encode("utf-8"), (template_directory / name).read_bytes()):
        digest.update(len(value).to_bytes(8, "big") + value)
    return digest.hexdigest()
