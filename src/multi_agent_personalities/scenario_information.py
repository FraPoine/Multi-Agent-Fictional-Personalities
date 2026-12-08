"""Offline scenario loading, allocation and initial visibility projection."""

from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml

from multi_agent_personalities.models.scenario import (
    InformationAllocation, InformationCondition, ParticipantAssignment,
    ParticipantInformation, Scenario,
)

SCENARIO_DIRECTORY = Path(__file__).resolve().parents[2] / "configs/conversation/scenarios/public"


def load_scenario(path: Path) -> Scenario:
    """Load exactly one runtime definition; never discover or open answer keys."""
    return Scenario.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_scenarios(directory: Path = SCENARIO_DIRECTORY) -> tuple[Scenario, ...]:
    """Load a catalogue, rejecting duplicate scenario identities across files."""
    scenarios = tuple(load_scenario(p) for p in sorted(directory.glob("*.yaml")))
    ids = tuple(s.scenario_id for s in scenarios)
    if len(ids) != len(set(ids)):
        raise ValueError("scenario IDs must be unique within the catalogue")
    return scenarios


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


def project_information(
    scenario: Scenario, allocation: InformationAllocation, *,
    participant_id: str, information_mode: str,
) -> ParticipantInformation:
    """Project initial information only; identical evidence objects in both modes."""
    mode = InformationCondition(information_mode=information_mode).information_mode
    validate_allocation(scenario, allocation)
    if participant_id not in allocation.participant_ids:
        raise ValueError("unknown participant ID")
    owned = next(a.evidence_ids for a in allocation.assignments if a.participant_id == participant_id)
    evidence = tuple(e for e in scenario.distributable_evidence
                     if mode == "shared" or e.evidence_id in owned)
    return ParticipantInformation(
        scenario_id=scenario.scenario_id, scenario_version=scenario.version,
        participant_id=participant_id, information_mode=mode, title=scenario.title,
        public_background=scenario.public_background, objective=scenario.objective,
        hypotheses=scenario.hypotheses, public_evidence=scenario.public_evidence,
        available_evidence=evidence,
    )
