"""Independent amplification source version and validated-content fingerprints."""

from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

from multi_agent_personalities.models.behavioral_profile import BehavioralProfile

PROMPT_DIRECTORY = Path(__file__).resolve().parents[2] / "prompts"
BEHAVIORAL_AMPLIFICATION_VERSION = "behavioral_amplification_v1"
AMPLIFICATION_TEMPLATES = MappingProxyType({
    BEHAVIORAL_AMPLIFICATION_VERSION: "conversation/behavioral_amplification_v1.j2",
})


def amplification_template_name(version: str) -> str:
    if not isinstance(version, str) or version not in AMPLIFICATION_TEMPLATES:
        raise ValueError(f"unsupported behavioral amplification version: {version!r}")
    return AMPLIFICATION_TEMPLATES[version]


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


def behavioral_profile_sha256(profile: BehavioralProfile) -> str:
    """Hash all validated profile content, including operator-only provenance.

    Sorted compact JSON matches the scenario-content convention. Tendency and
    reference order are retained; YAML layout does not enter this fingerprint.
    This is not a fingerprint of a rendered prompt or a source-Persona check.
    """
    if not isinstance(profile, BehavioralProfile):
        raise ValueError("behavioral_profile must be a BehavioralProfile")
    content = json.dumps(profile.model_dump(mode="json"), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
    return sha256(content.encode("utf-8")).hexdigest()
