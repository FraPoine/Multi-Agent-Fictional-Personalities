"""Operator-only scenario provenance; never forward this aggregate to an agent."""

from hashlib import sha256
import json
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from multi_agent_personalities.models.scenario import (
    FrozenModel, Identifier, InformationAllocation, InformationMode, Scenario,
)
from multi_agent_personalities.scenario_information import validate_allocation, cyclic_allocation
from multi_agent_personalities.scenario_prompt_sources import (
    SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION, _sources,
)

Digest = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


def scenario_sha256(scenario: Scenario) -> str:
    """Hash the validated content, independent of YAML formatting and file names."""
    content = json.dumps(scenario.model_dump(mode="json"), sort_keys=True,
                         ensure_ascii=False, separators=(",", ":"))
    return sha256(content.encode("utf-8")).hexdigest()


class PromptSource(FrozenModel):
    path: str
    content: str


def source_sha256(sources: tuple[PromptSource, ...]) -> str:
    digest = sha256()
    for source in sources:
        for data in (source.path.encode("utf-8"), source.content.encode("utf-8")):
            digest.update(len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


class ScenarioProvenance(FrozenModel):
    scenario_id: Identifier
    scenario_version: Annotated[int, Field(strict=True, ge=1)]
    scenario_content_sha256: Digest
    scenario_snapshot: Scenario
    information_mode: InformationMode
    evidence_rotation: Annotated[int, Field(strict=True, ge=0)]
    participant_ids: tuple[Identifier, ...] = Field(min_length=2)
    allocation: InformationAllocation
    scenario_context_version: str = SCENARIO_CONTEXT_VERSION
    information_policy_version: str = SCENARIO_POLICY_VERSION
    scenario_context_sha256: Digest
    prompt_sources: tuple[PromptSource, ...]

    @model_validator(mode="after")
    def validate_snapshot(self) -> "ScenarioProvenance":
        if (self.scenario_id, self.scenario_version) != (
                self.scenario_snapshot.scenario_id, self.scenario_snapshot.version):
            raise ValueError("scenario provenance identity must match snapshot")
        if scenario_sha256(self.scenario_snapshot) != self.scenario_content_sha256:
            raise ValueError("scenario content fingerprint must match snapshot")
        validate_allocation(self.scenario_snapshot, self.allocation)
        if self.participant_ids != self.allocation.participant_ids:
            raise ValueError("scenario participants must match allocation order")
        if self.allocation != cyclic_allocation(
            self.scenario_snapshot, self.participant_ids, rotation=self.evidence_rotation,
        ):
            raise ValueError("scenario allocation must match the declared rotation")
        paths = tuple(s.path for s in self.prompt_sources)
        if len(paths) != len(set(paths)):
            raise ValueError("prompt source paths must be unique")
        extension = _sources(self.scenario_context_version, self.information_policy_version)
        by_path = {s.path: s for s in self.prompt_sources}
        if any(p not in by_path for p in extension):
            raise ValueError("scenario prompt source snapshot is incomplete")
        if source_sha256(tuple(by_path[p] for p in extension)) != self.scenario_context_sha256:
            raise ValueError("scenario context fingerprint must match sources")
        return self
