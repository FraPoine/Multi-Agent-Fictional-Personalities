"""Immutable operator-only amplification inputs; validates entirely from snapshots."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from multi_agent_personalities.models.behavioral_profile import (
    BehavioralProfile, BehavioralProfileCatalog, FrozenModel, Identifier,
    Digest, PersonaSource, validate_behavioral_persona, behavioral_profile_sha256,
)
from multi_agent_personalities.models.persona import Persona
from multi_agent_personalities.models.scenario_run import PromptSource, source_sha256
from multi_agent_personalities.behavioral_versions import (
    BEHAVIORAL_AMPLIFICATION_VERSION, amplification_template_name,
)


class CapturedPersona(FrozenModel):
    character_id: Identifier
    source: PersonaSource
    content: Annotated[str, StringConstraints(strict=True, min_length=1)]

    def persona(self) -> Persona:
        """Produce a private runtime copy from the original captured text."""
        return Persona.model_validate_json(self.content)

    @model_validator(mode="after")
    def validate_capture(self) -> "CapturedPersona":
        if sha256(self.content.encode("utf-8")).hexdigest() != self.source.sha256:
            raise ValueError("captured Persona fingerprint mismatch")
        if self.persona().character_id != self.character_id:
            raise ValueError("captured Persona identity mismatch")
        return self


class BehavioralProfileBinding(FrozenModel):
    character_id: Identifier
    profile_snapshot: BehavioralProfile
    profile_content_sha256: Digest
    persona_snapshot: CapturedPersona

    @model_validator(mode="after")
    def validate_binding(self) -> "BehavioralProfileBinding":
        profile = self.profile_snapshot
        if self.character_id != profile.character_id or self.character_id != self.persona_snapshot.character_id:
            raise ValueError("behavioral profile binding identity mismatch")
        if behavioral_profile_sha256(profile) != self.profile_content_sha256:
            raise ValueError("behavioral profile content fingerprint mismatch")
        if profile.source_persona != self.persona_snapshot.source:
            raise ValueError("behavioral profile must bind to the exact captured Persona source")
        validate_behavioral_persona(profile, self.persona_snapshot.content.encode("utf-8"))
        return self


class AmplificationProvenance(FrozenModel):
    condition: Literal["behavioral_v1"] = "behavioral_v1"
    mechanism_version: Literal["behavioral_amplification_v1"] = BEHAVIORAL_AMPLIFICATION_VERSION
    bindings: tuple[BehavioralProfileBinding, ...] = Field(min_length=2)
    prompt_sources: tuple[PromptSource, ...] = Field(min_length=1)
    amplification_template_sha256: Digest

    @model_validator(mode="after")
    def validate_provenance(self) -> "AmplificationProvenance":
        BehavioralProfileCatalog(profiles=tuple(b.profile_snapshot for b in self.bindings))
        paths = tuple(s.path for s in self.prompt_sources)
        if len(set(paths)) != len(paths):
            raise ValueError("amplification prompt snapshot paths must be unique")
        name = amplification_template_name(self.mechanism_version)
        if paths[-1] != name:
            raise ValueError("amplification template must end the prompt source snapshot")
        if source_sha256(self.prompt_sources[-1:]) != self.amplification_template_sha256:
            raise ValueError("amplification template fingerprint mismatch")
        return self
