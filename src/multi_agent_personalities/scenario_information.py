"""Offline scenario loading, allocation and initial visibility projection."""

from pathlib import Path

import yaml

# Re-export the pure domain helpers at their original public import paths.
from multi_agent_personalities.models.scenario import (
    InformationAllocation, InformationCondition, ParticipantAssignment,
    ParticipantInformation, Scenario,
    explicit_allocation, cyclic_allocation, validate_allocation,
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
