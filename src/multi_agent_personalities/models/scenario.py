"""Scenario domain schemas and pure rules; no loading or orchestration dependencies."""

from collections.abc import Mapping, Sequence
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


def explicit_allocation(
    scenario: Scenario, participant_ids: Sequence[str],
    assignments: Mapping[str, Sequence[str]],
) -> InformationAllocation:
    """Validate complete explicit ownership, independent of mapping insertion order."""
    if set(assignments) != set(participant_ids):
        raise ValueError("assignment keys must match participant IDs")
    return InformationAllocation(
        scenario_id=scenario.scenario_id, scenario_version=scenario.version,
        participant_ids=tuple(participant_ids),
        distributable_evidence_ids=tuple(e.evidence_id for e in scenario.distributable_evidence),
        assignments=tuple(ParticipantAssignment(participant_id=p, evidence_ids=tuple(assignments[p]))
                          for p in participant_ids),
    )


def cyclic_allocation(
    scenario: Scenario, participant_ids: Sequence[str], *, rotation: int = 0,
) -> InformationAllocation:
    """Shift ownership; participant i gets package i+r when counts match.

    For unequal counts the base round-robin bundles rotate between participants.
    Caller-supplied participant order and authored package order are authoritative.
    """
    if type(rotation) is not int or rotation < 0:
        raise ValueError("rotation must be a non-negative integer")
    if len(participant_ids) < 2 or len(set(participant_ids)) != len(participant_ids):
        raise ValueError("at least two unique participant IDs are required")
    n = len(participant_ids)
    assignments = {p: [] for p in participant_ids}
    for index, evidence in enumerate(scenario.distributable_evidence):
        assignments[participant_ids[(index - rotation) % n]].append(evidence.evidence_id)
    return explicit_allocation(scenario, participant_ids, assignments)


def validate_allocation(scenario: Scenario, allocation: InformationAllocation) -> None:
    """Reject allocations for another scenario/version or evidence snapshot."""
    if (allocation.scenario_id != scenario.scenario_id
            or allocation.scenario_version != scenario.version
            or allocation.distributable_evidence_ids != tuple(
                e.evidence_id for e in scenario.distributable_evidence)):
        raise ValueError("allocation must match scenario identity, version and evidence order")


def scenario_topic(scenario: Scenario) -> str:
    """Only trusted public fields; no private packages in the shared topic."""
    return f"{scenario.title}\n\n{scenario.public_background}\n\n{scenario.objective}"
