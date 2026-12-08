"""Validated application selection and immutable orchestration inputs."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, model_validator

from multi_agent_personalities.models.scenario import FrozenModel, Identifier, InformationMode, Scenario
from multi_agent_personalities.scenario_information import load_scenarios


class ScenarioSelection(FrozenModel):
    scenario_id: Identifier | None = None
    information_mode: InformationMode | None = None
    evidence_rotation: Annotated[int, Field(strict=True, ge=0)] = 0

    @model_validator(mode="after")
    def validate_condition(self) -> "ScenarioSelection":
        if self.scenario_id is None and (self.information_mode is not None or self.evidence_rotation != 0):
            raise ValueError("information mode and evidence rotation require a scenario")
        return self


def resolve_scenario(selection: ScenarioSelection, *, project_root: Path,
                     participant_count: int, topic: str | None) -> tuple[Scenario | None, str]:
    if selection.scenario_id is None:
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError("topic must not be empty")
        return None, topic
    if topic is not None:
        raise ValueError("a scenario cannot be combined with a topic override")
    if participant_count != 3:
        raise ValueError("authored scenario conversations require exactly three participants")
    scenarios = load_scenarios(project_root / "configs/conversation/scenarios/public")
    scenario = next((s for s in scenarios if s.scenario_id == selection.scenario_id), None)
    if scenario is None:
        raise ValueError(f"unknown scenario: {selection.scenario_id!r}")
    return scenario, scenario_topic(scenario)


def scenario_topic(scenario: Scenario) -> str:
    """Only trusted public fields; no private packages in the shared topic."""
    return f"{scenario.title}\n\n{scenario.public_background}\n\n{scenario.objective}"
