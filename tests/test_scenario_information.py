"""Deterministic contract tests for the standalone initial-information boundary."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
import yaml

from multi_agent_personalities.models.scenario import (
    InformationAllocation, InformationCondition, Scenario,
)
from multi_agent_personalities.scenario_information import (
    SCENARIO_DIRECTORY, cyclic_allocation, explicit_allocation, load_scenario,
    load_scenarios, project_information,
)
from multi_agent_personalities.evaluation.scenario_ground_truth import load_ground_truth

PARTICIPANTS = ("participant_1", "participant_2", "participant_3")


@pytest.fixture(params=sorted(SCENARIO_DIRECTORY.glob("*.yaml")), ids=lambda p: p.stem)
def scenario(request):
    return load_scenario(request.param)


def test_authored_catalogue_and_truth(scenario):
    assert {s.scenario_id for s in load_scenarios()} == {
        "missing_museum_register", "apprentices_mistake",
    }
    assert len(scenario.distributable_evidence) == 3
    path = SCENARIO_DIRECTORY.parent / "ground_truth" / f"{scenario.scenario_id}_v1.yaml"
    truth = load_ground_truth(path, scenario=scenario)
    assert set(e.evidence_id for e in scenario.distributable_evidence) <= set(truth.supporting_evidence_ids)
    assert "correct_explanation" not in scenario.model_dump()
    assert "ground_truth" not in Scenario.model_fields
    assert Scenario.model_validate_json(scenario.model_dump_json()) == scenario
    with pytest.raises(ValidationError):
        scenario.title = "changed"
    with pytest.raises(ValidationError):
        scenario.distributable_evidence[0].content = "changed"


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(scenario_id="../invalid"),
    lambda d: d.update(version=True),
    lambda d: d.update(title="  "),
    lambda d: d.update(objective=""),
    lambda d: d.update(public_background=""),
    lambda d: d.update(ground_truth="spoiler"),
    lambda d: d["distributable_evidence"][0].update(content=" "),
    lambda d: d["distributable_evidence"][0].update(source=" "),
    lambda d: d["distributable_evidence"][1].update(evidence_id="package_a"),
    lambda d: d["public_evidence"][0].update(evidence_id="package_a"),
    lambda d: d["hypotheses"][1].update(hypothesis_id=d["hypotheses"][0]["hypothesis_id"]),
])
def test_invalid_scenario(scenario, mutation):
    data = scenario.model_dump(mode="json")
    mutation(data)
    with pytest.raises(ValidationError):
        Scenario.model_validate(data)


def test_catalogue_rejects_duplicate_ids(scenario, tmp_path):
    for name in ("one.yaml", "two.yaml"):
        (tmp_path / name).write_text(yaml.safe_dump(scenario.model_dump(mode="json")))
    with pytest.raises(ValueError, match="scenario IDs"):
        load_scenarios(tmp_path)


def test_rotation_counterbalance(scenario):
    expected = [("package_a", "package_b", "package_c"),
                ("package_b", "package_c", "package_a"),
                ("package_c", "package_a", "package_b")]
    for rotation, order in enumerate(expected):
        allocation = cyclic_allocation(scenario, PARTICIPANTS, rotation=rotation)
        assert tuple(a.evidence_ids[0] for a in allocation.assignments) == order
        assert allocation == cyclic_allocation(scenario, PARTICIPANTS, rotation=rotation)
        assert allocation == cyclic_allocation(scenario, PARTICIPANTS, rotation=rotation + 3)
        assert InformationAllocation.model_validate_json(allocation.model_dump_json()) == allocation
    for participant in PARTICIPANTS:
        assert {cyclic_allocation(scenario, PARTICIPANTS, rotation=r).assignments[
            PARTICIPANTS.index(participant)].evidence_ids[0] for r in range(3)} == set(expected[0])


def test_generic_unequal_allocation(scenario):
    for participants in (("alpha", "beta"), ("one", "two", "three", "four")):
        for r in range(len(participants)):
            allocation = cyclic_allocation(scenario, participants, rotation=r)
            ids = [e for a in allocation.assignments for e in a.evidence_ids]
            assert sorted(ids) == ["package_a", "package_b", "package_c"]


@pytest.mark.parametrize("assignments", [
    {"participant_1": ["package_a"], "participant_2": ["package_b"]},
    {"participant_1": ["package_a"], "participant_2": ["package_b"], "stranger": ["package_c"]},
    dict(zip(PARTICIPANTS, (["package_a"], ["package_b"], []))),
    dict(zip(PARTICIPANTS, (["package_a"], ["package_b"], ["package_a", "package_c"]))),
    dict(zip(PARTICIPANTS, (["unknown"], ["package_b"], ["package_c"]))),
    dict(zip(PARTICIPANTS, (["public_damage"], ["package_b"], ["package_c"]))),
])
def test_invalid_explicit_allocation(scenario, assignments):
    with pytest.raises(ValueError):
        explicit_allocation(scenario, PARTICIPANTS, assignments)


@pytest.mark.parametrize("participants", [("same", "same"), ("only",), ("bad id", "valid"), ("", "valid")])
def test_invalid_participants(scenario, participants):
    with pytest.raises(ValueError):
        cyclic_allocation(scenario, participants)


@pytest.mark.parametrize("rotation", [-1, True, 1.5, "1"])
def test_invalid_rotation(scenario, rotation):
    with pytest.raises(ValueError):
        cyclic_allocation(scenario, PARTICIPANTS, rotation=rotation)


def test_explicit_and_projections(scenario):
    mapping = dict(zip(reversed(PARTICIPANTS), (["package_c"], ["package_b"], ["package_a"])))
    allocation = explicit_allocation(scenario, PARTICIPANTS, mapping)
    assert allocation == cyclic_allocation(scenario, PARTICIPANTS)
    private_views = []
    for i, participant in enumerate(PARTICIPANTS):
        shared = project_information(scenario, allocation, participant_id=participant, information_mode="shared")
        private = project_information(scenario, allocation, participant_id=participant, information_mode="distributed")
        assert shared.available_evidence == scenario.distributable_evidence
        assert private.available_evidence == (scenario.distributable_evidence[i],)
        assert shared.public_evidence == private.public_evidence == scenario.public_evidence
        assert shared.public_background == private.public_background == scenario.public_background
        assert shared.objective == private.objective == scenario.objective
        assert shared.hypotheses == private.hypotheses == scenario.hypotheses
        serialized = private.model_dump_json()
        for j, evidence in enumerate(scenario.distributable_evidence):
            if i != j:
                assert evidence.evidence_id not in serialized
                assert evidence.content not in serialized
        assert "assignments" not in serialized and "correct_explanation" not in serialized
        private_views.append(private)
    assert private_views[0].available_evidence != private_views[1].available_evidence
    with pytest.raises(ValueError, match="unknown participant"):
        project_information(scenario, allocation, participant_id="stranger", information_mode="shared")
    with pytest.raises(ValidationError):
        project_information(scenario, allocation, participant_id=PARTICIPANTS[0], information_mode="other")
    for field, value in (("scenario_id", "wrong"), ("scenario_version", 2),
                         ("distributable_evidence_ids", ("x", "y", "z"))):
        # Construct a structurally valid but foreign allocation.
        data = allocation.model_dump(mode="json")
        data[field] = value
        if field == "distributable_evidence_ids":
            for assignment, identifier in zip(data["assignments"], value):
                assignment["evidence_ids"] = [identifier]
        foreign = InformationAllocation.model_validate(data)
        with pytest.raises(ValueError, match="must match scenario"):
            project_information(scenario, foreign, participant_id=PARTICIPANTS[0], information_mode="shared")


@pytest.mark.parametrize("mode", ["shared", "distributed"])
def test_information_condition(mode):
    assert InformationCondition(information_mode=mode).information_mode == mode


@pytest.mark.parametrize("field,value", [
    ("scenario_id", "wrong"), ("scenario_version", 2),
    ("correct_hypothesis_id", "unknown"), ("correct_explanation", " "),
    ("supporting_evidence_ids", ["unknown"]),
    ("supporting_evidence_ids", ["package_a", "package_a"]),
    ("alternatives", [{"hypothesis_id": "unknown", "reason": "A reason"}]),
])
def test_invalid_ground_truth(scenario, tmp_path, field, value):
    path = SCENARIO_DIRECTORY.parent / "ground_truth" / f"{scenario.scenario_id}_v1.yaml"
    data = yaml.safe_load(path.read_text())
    data[field] = value
    target = tmp_path / "truth.yaml"
    target.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        load_ground_truth(target, scenario=scenario)


def test_runtime_loader_never_opens_ground_truth(monkeypatch, scenario):
    original = Path.read_text
    reads = []

    def guarded_read(path, *args, **kwargs):
        assert "ground_truth" not in path.parts
        reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read)
    assert len(load_scenarios()) == 2
    assert len(reads) == 2


def test_runtime_model_rejects_answer_key(scenario, tmp_path):
    path = SCENARIO_DIRECTORY.parent / "ground_truth" / f"{scenario.scenario_id}_v1.yaml"
    with pytest.raises(ValidationError):
        load_scenario(path)
    data = scenario.model_dump(mode="json")
    data["correct_explanation"] = "spoiler"
    target = tmp_path / "scenario.yaml"
    target.write_text(json.dumps(data))
    with pytest.raises(ValidationError):
        load_scenario(target)


@pytest.mark.parametrize("mutation", [
    lambda d: d["assignments"].reverse(),
    lambda d: d["assignments"].pop(),
    lambda d: d["assignments"][0].update(participant_id="unknown"),
    lambda d: d["assignments"][0].update(evidence_ids=[]),
    lambda d: d["assignments"][0].update(evidence_ids=["package_b"]),
    lambda d: d.update(distributable_evidence_ids=["package_a", "package_a", "package_c"]),
])
def test_allocation_schema_rejects_malformed_snapshot(scenario, mutation):
    data = cyclic_allocation(scenario, PARTICIPANTS).model_dump(mode="json")
    mutation(data)
    with pytest.raises(ValidationError):
        InformationAllocation.model_validate(data)


def test_ground_truth_rejects_conflicting_or_duplicate_alternatives(scenario, tmp_path):
    source = SCENARIO_DIRECTORY.parent / "ground_truth" / f"{scenario.scenario_id}_v1.yaml"
    data = yaml.safe_load(source.read_text())
    for alternatives in (
        [{"hypothesis_id": data["correct_hypothesis_id"], "reason": "Contradiction"}],
        [data["alternatives"][0], data["alternatives"][0]],
    ):
        data["alternatives"] = alternatives
        target = tmp_path / "truth.yaml"
        target.write_text(yaml.safe_dump(data))
        with pytest.raises(ValidationError):
            load_ground_truth(target, scenario=scenario)
