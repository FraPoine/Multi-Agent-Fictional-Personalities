"""Explicit offline loading and source validation for behavioral profiles."""

from collections.abc import Sequence
from pathlib import Path

import yaml

from multi_agent_personalities.models.behavioral_profile import (
    BehavioralProfile, BehavioralProfileCatalog, validate_behavioral_persona,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIRECTORY = PROJECT_ROOT / "configs/behavioral_profiles"
EXPERIMENTAL_CHARACTER_IDS = ("sherlock_holmes", "hercule_poirot", "professor_layton")


class _UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ValueError("behavioral profile YAML keys must be strings")
            if key in result:
                raise ValueError(f"duplicate behavioral profile YAML key: {key}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def load_behavioral_profile(
    path: Path, *, project_root: Path = PROJECT_ROOT,
    expected_character_id: str | None = None,
    source_persona_bytes: bytes | None = None,
) -> BehavioralProfile:
    """Load one definition and verify identity, exact Persona bytes and field references.

    No alternate source, Persona regeneration, provider construction or fallback
    profile is attempted. Source paths are resolved only beneath project_root.
    Orchestration may supply already captured source_persona_bytes to avoid a
    second source read; it must also bind the declared path to its captured path.
    """
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ValueError(f"unable to load behavioral profile: {path}") from error
    profile = BehavioralProfile.model_validate(data)
    if expected_character_id is not None and profile.character_id != expected_character_id:
        raise ValueError("behavioral profile character does not match the requested character")
    root = Path(project_root).resolve()
    source_path = (root / profile.source_persona.path).resolve()
    if not source_path.is_relative_to(root):
        raise ValueError("source Persona path escapes project root")
    try:
        raw = source_path.read_bytes() if source_persona_bytes is None else source_persona_bytes
    except OSError as error:
        raise ValueError(f"unable to read source Persona: {profile.source_persona.path}") from error
    validate_behavioral_persona(profile, raw)
    return profile


def load_behavioral_profiles(
    directory: Path = PROFILE_DIRECTORY, *, project_root: Path = PROJECT_ROOT,
    expected_character_ids: Sequence[str] = EXPERIMENTAL_CHARACTER_IDS,
) -> tuple[BehavioralProfile, ...]:
    """Require exactly one profile per expected identity, returned in requested order."""
    if (isinstance(expected_character_ids, (str, bytes)) or not expected_character_ids
            or any(not isinstance(value, str) or not value.strip() for value in expected_character_ids)
            or len(set(expected_character_ids)) != len(expected_character_ids)):
        raise ValueError("expected character IDs must be a nonempty sequence of unique identifiers")
    catalog = BehavioralProfileCatalog(profiles=tuple(
        load_behavioral_profile(path, project_root=project_root)
        for path in sorted(Path(directory).glob("*.yaml"))
    ))
    by_character = {p.character_id: p for p in catalog.profiles}
    if set(by_character) != set(expected_character_ids):
        raise ValueError("behavioral profile catalogue must match exactly the expected characters")
    return tuple(by_character[character_id] for character_id in expected_character_ids)
