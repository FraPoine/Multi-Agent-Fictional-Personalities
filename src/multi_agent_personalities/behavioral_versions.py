"""Pure amplification versions and selection rules; no model/loader dependencies."""

from types import MappingProxyType
from typing import Literal

BEHAVIORAL_AMPLIFICATION_VERSION = "behavioral_amplification_v1"
AMPLIFICATION_TEMPLATES = MappingProxyType({
    BEHAVIORAL_AMPLIFICATION_VERSION: "conversation/behavioral_amplification_v1.j2",
})


def amplification_template_name(version: str) -> str:
    if not isinstance(version, str) or version not in AMPLIFICATION_TEMPLATES:
        raise ValueError(f"unsupported behavioral amplification version: {version!r}")
    return AMPLIFICATION_TEMPLATES[version]

TraitAmplification = Literal["off", "behavioral_v1"]


def validate_trait_amplification(value: str) -> None:
    if not isinstance(value, str) or value not in ("off", "behavioral_v1"):
        raise ValueError("trait_amplification must be off or behavioral_v1")
