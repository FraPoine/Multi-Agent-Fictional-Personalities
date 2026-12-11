"""Standalone behavioral intervention schemas; no loader or runtime dependencies."""

from hashlib import sha256
import json
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from multi_agent_personalities.models.persona import Persona

Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")]
Digest = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]
Dimension = Literal["cognitive", "attentional", "behavioral", "social", "ethical"]
PersonaField = Literal[
    "description", "speaking_style", "reasoning_style", "personality_traits", "behavior_rules", "example_messages",
]


class FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PersonaSource(FrozenModel):
    path: Text
    sha256: Digest

    @field_validator("path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if (path.is_absolute() or path.as_posix() != value
                or any(part in {".", ".."} for part in path.parts)
                or "\\" in value or ":" in value or value == "."):
            raise ValueError("source Persona path must be a canonical repository-relative POSIX path")
        return value


class PersonaFieldReference(FrozenModel):
    """Operator-only exact reference into the fingerprinted source Persona."""

    field: PersonaField
    index: Annotated[int, Field(strict=True, ge=0)] | None = None
    quote: Annotated[str, StringConstraints(strict=True, min_length=1)]

    @field_validator("quote")
    @classmethod
    def validate_quote(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("supporting quote must not be blank")
        return value

    @model_validator(mode="after")
    def validate_index(self) -> "PersonaFieldReference":
        if (self.field == "description") != (self.index is None):
            raise ValueError("description has no index; Persona list fields require an index")
        return self


class TendencyAuthorship(FrozenModel):
    persona_refs: tuple[PersonaFieldReference, ...] = Field(min_length=1)
    design_interpretation: Text

    @model_validator(mode="after")
    def validate_unique_references(self) -> "TendencyAuthorship":
        refs = tuple((ref.field, ref.index) for ref in self.persona_refs)
        if len(set(refs)) != len(refs):
            raise ValueError("supporting Persona field references must be unique within a tendency")
        return self


class BehavioralTendency(FrozenModel):
    tendency_id: Identifier
    dimensions: tuple[Dimension, ...] = Field(min_length=1)
    activation_condition: Text
    attention_priority: Text
    preferred_behavior: Text
    boundaries: Text
    authorship: TendencyAuthorship

    @field_validator("dimensions")
    @classmethod
    def validate_dimensions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("dimensions must not repeat")
        return value


class BehavioralProfile(FrozenModel):
    profile_id: Identifier
    character_id: Identifier
    profile_version: Annotated[int, Field(strict=True, ge=1, le=1)]
    source_persona: PersonaSource
    tendencies: tuple[BehavioralTendency, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_tendency_ids(self) -> "BehavioralProfile":
        ids = tuple(t.tendency_id for t in self.tendencies)
        if len(set(ids)) != len(ids):
            raise ValueError("tendency IDs must be unique within a profile")
        return self


class BehavioralProfileCatalog(FrozenModel):
    profiles: tuple[BehavioralProfile, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_profiles(self) -> "BehavioralProfileCatalog":
        for field in ("profile_id", "character_id"):
            values = tuple(getattr(profile, field) for profile in self.profiles)
            if len(set(values)) != len(values):
                raise ValueError(f"catalogue {field} values must be unique")
        return self


def validate_behavioral_persona(profile: BehavioralProfile, raw: bytes) -> Persona:
    """Verify exact captured Persona bytes and every supporting reference, without I/O."""
    if sha256(raw).hexdigest() != profile.source_persona.sha256:
        raise ValueError("source Persona fingerprint does not match behavioral profile")
    persona = Persona.model_validate_json(raw)
    if persona.character_id != profile.character_id:
        raise ValueError("behavioral profile character does not match source Persona")
    for tendency in profile.tendencies:
        for ref in tendency.authorship.persona_refs:
            value = getattr(persona, ref.field)
            if ref.index is not None:
                if ref.index >= len(value):
                    raise ValueError(f"unknown Persona field index: {ref.field}[{ref.index}]")
                value = value[ref.index]
            if value != ref.quote:
                raise ValueError(f"supporting Persona quote mismatch in {tendency.tendency_id}: {ref.field}")
    return persona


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
