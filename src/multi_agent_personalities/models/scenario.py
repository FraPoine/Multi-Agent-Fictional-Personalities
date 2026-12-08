"""Immutable initial-information schemas; no persona or evaluation dependencies."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

InformationMode = Literal["shared", "distributed"]
Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, StringConstraints(
    strict=True, min_length=1, pattern=r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$",
)]


class FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def require_unique(values: tuple[str, ...], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must be unique")


class ScenarioEvidence(FrozenModel):
    """One indivisible evidence package, independent of participant identity."""

    evidence_id: Identifier
    content: Text
    source: Text | None = None


class ScenarioHypothesis(FrozenModel):
    hypothesis_id: Identifier
    explanation: Text


class Scenario(FrozenModel):
    """Full initial evidence pool, never an agent-specific context or answer key."""

    scenario_id: Identifier
    version: Annotated[int, Field(strict=True, ge=1)]
    title: Text
    public_background: Text
    objective: Text
    hypotheses: tuple[ScenarioHypothesis, ...] = Field(min_length=2)
    public_evidence: tuple[ScenarioEvidence, ...] = ()
    distributable_evidence: tuple[ScenarioEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ids(self) -> "Scenario":
        require_unique(tuple(h.hypothesis_id for h in self.hypotheses), "hypothesis IDs")
        require_unique(tuple(e.evidence_id for e in self.public_evidence + self.distributable_evidence),
                       "public and distributable evidence IDs")
        return self


class ParticipantAssignment(FrozenModel):
    participant_id: Identifier
    evidence_ids: tuple[Identifier, ...] = ()


class InformationAllocation(FrozenModel):
    """Auditable complete ownership of an ordered evidence-ID snapshot."""

    scenario_id: Identifier
    scenario_version: Annotated[int, Field(strict=True, ge=1)]
    participant_ids: tuple[Identifier, ...] = Field(min_length=2)
    distributable_evidence_ids: tuple[Identifier, ...] = Field(min_length=1)
    assignments: tuple[ParticipantAssignment, ...]

    @model_validator(mode="after")
    def validate_coverage(self) -> "InformationAllocation":
        require_unique(self.participant_ids, "participant IDs")
        require_unique(self.distributable_evidence_ids, "distributable evidence IDs")
        if tuple(a.participant_id for a in self.assignments) != self.participant_ids:
            raise ValueError("assignments must match the complete participant order")
        assigned = tuple(e for a in self.assignments for e in a.evidence_ids)
        require_unique(assigned, "evidence assignments")
        if set(assigned) != set(self.distributable_evidence_ids):
            raise ValueError("assignments must cover exactly the distributable evidence")
        return self


class InformationCondition(FrozenModel):
    information_mode: InformationMode


class ParticipantInformation(FrozenModel):
    """Safe initial view: contains neither other private packages nor allocation."""

    scenario_id: Identifier
    scenario_version: Annotated[int, Field(strict=True, ge=1)]
    participant_id: Identifier
    information_mode: InformationMode
    title: Text
    public_background: Text
    objective: Text
    hypotheses: tuple[ScenarioHypothesis, ...]
    public_evidence: tuple[ScenarioEvidence, ...]
    available_evidence: tuple[ScenarioEvidence, ...]
