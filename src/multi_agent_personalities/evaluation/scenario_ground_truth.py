"""Evaluation-only answer keys. Runtime loading never imports this module."""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import Field, model_validator

from multi_agent_personalities.models.scenario import (
    FrozenModel, Identifier, Scenario, Text, require_unique,
)


class RejectedExplanation(FrozenModel):
    hypothesis_id: Identifier
    reason: Text


class ScenarioGroundTruth(FrozenModel):
    scenario_id: Identifier
    scenario_version: Annotated[int, Field(strict=True, ge=1)]
    correct_hypothesis_id: Identifier
    correct_explanation: Text
    supporting_evidence_ids: tuple[Identifier, ...] = Field(min_length=1)
    evidence_rationale: Text
    alternatives: tuple[RejectedExplanation, ...] = ()

    @model_validator(mode="after")
    def validate_unique_references(self) -> "ScenarioGroundTruth":
        require_unique(self.supporting_evidence_ids, "supporting evidence IDs")
        alternatives = tuple(a.hypothesis_id for a in self.alternatives)
        require_unique(alternatives, "alternative hypothesis IDs")
        if self.correct_hypothesis_id in alternatives:
            raise ValueError("correct hypothesis cannot also be rejected")
        return self


def load_ground_truth(path: Path, *, scenario: Scenario) -> ScenarioGroundTruth:
    """Explicitly open an answer key and validate all references against its scenario."""
    truth = ScenarioGroundTruth.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if (truth.scenario_id, truth.scenario_version) != (scenario.scenario_id, scenario.version):
        raise ValueError("ground truth must match scenario identity and version")
    hypotheses = {h.hypothesis_id for h in scenario.hypotheses}
    if {truth.correct_hypothesis_id, *(a.hypothesis_id for a in truth.alternatives)} - hypotheses:
        raise ValueError("unknown ground-truth hypothesis reference")
    evidence_ids = {e.evidence_id for e in scenario.public_evidence + scenario.distributable_evidence}
    if set(truth.supporting_evidence_ids) - evidence_ids:
        raise ValueError("unknown ground-truth evidence reference")
    return truth
