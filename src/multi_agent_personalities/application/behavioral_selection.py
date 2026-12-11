"""Resolve selected authored profiles against already captured generation inputs."""

from pathlib import Path
from collections.abc import Sequence

from multi_agent_personalities.behavioral_profiles import EXPERIMENTAL_CHARACTER_IDS, load_behavioral_profile
from multi_agent_personalities.models.behavioral_run import CapturedPersona
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile


class AmplificationConfigurationError(ValueError):
    """Actionable pre-generation failure, safe to show without operator inputs."""


def resolve_behavioral_profiles(
    snapshots: Sequence[CapturedPersona], *, project_root: Path,
) -> tuple[BehavioralProfile, ...]:
    unsupported = [s.character_id for s in snapshots if s.character_id not in EXPERIMENTAL_CHARACTER_IDS]
    if unsupported:
        raise AmplificationConfigurationError(f"Trait Amplification has no authored profile for {', '.join(unsupported)}; select Holmes, Poirot or Layton, or turn it off")
    profiles = []
    for snapshot in snapshots:
        try:
            profile = load_behavioral_profile(
                project_root / "configs/behavioral_profiles" / f"{snapshot.character_id}_v1.yaml",
                project_root=project_root, expected_character_id=snapshot.character_id,
                source_persona_bytes=snapshot.content.encode("utf-8"),
            )
        except (ValueError, OSError) as error:
            raise AmplificationConfigurationError(
                f"Incompatible behavioral profile for {snapshot.character_id}; check its configured Persona source, fingerprint and supporting references, or turn Trait Amplification off"
            ) from error
        if profile.source_persona != snapshot.source:
            raise AmplificationConfigurationError(f"incompatible captured Persona source for {snapshot.character_id}; use the profile's exact source path and bytes, or turn Trait Amplification off")
        profiles.append(profile)
    return tuple(profiles)
