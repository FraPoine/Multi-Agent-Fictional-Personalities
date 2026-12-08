"""Independent scenario prompt versions and source fingerprints."""

from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

PROMPT_DIRECTORY = Path(__file__).resolve().parents[2] / "prompts"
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
