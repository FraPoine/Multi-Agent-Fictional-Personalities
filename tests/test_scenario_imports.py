"""Fresh interpreters prevent import caches from masking dependency cycles."""

import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run_fresh(source: str, *arguments: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(source), *arguments],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("module", [
    "multi_agent_personalities.scenario_information",
    "multi_agent_personalities.models",
    "multi_agent_personalities.models.scenario",
    "multi_agent_personalities.models.scenario_run",
    "multi_agent_personalities.models.conversation",
    "multi_agent_personalities.scenario_execution",
])
def test_independent_module_import_and_existing_model_exports(module):
    run_fresh("""
        import importlib
        import sys

        importlib.import_module(sys.argv[1])
        if sys.argv[1].startswith('multi_agent_personalities.models'):
            assert 'multi_agent_personalities.scenario_information' not in sys.modules
            assert 'multi_agent_personalities.scenario_execution' not in sys.modules
        from multi_agent_personalities import models
        from multi_agent_personalities.models.conversation import ConversationRun
        from multi_agent_personalities.models.scenario_run import ScenarioProvenance

        assert models.ConversationRun is ConversationRun
        for name in models.__all__:
            assert getattr(models, name) is not None, name
        for name in models.LEGACY_ROUND_MODEL_NAMES:
            assert getattr(models, name) is not None, name
    """, module)


def test_standalone_loading_allocation_projection_and_public_helpers():
    run_fresh("""
        from multi_agent_personalities.scenario_information import (
            load_scenarios, explicit_allocation, cyclic_allocation,
            validate_allocation, project_information,
        )
        from multi_agent_personalities.scenario_execution import scenario_topic
        from multi_agent_personalities.models.scenario import InformationAllocation, ParticipantInformation
        from multi_agent_personalities.models import scenario as domain

        assert explicit_allocation is domain.explicit_allocation
        assert cyclic_allocation is domain.cyclic_allocation
        assert validate_allocation is domain.validate_allocation
        assert scenario_topic is domain.scenario_topic

        scenarios = load_scenarios()
        assert {s.scenario_id for s in scenarios} == {
            'missing_museum_register', 'apprentices_mistake',
        }
        participants = ('participant_1', 'participant_2', 'participant_3')
        for scenario in scenarios:
            ids = tuple(e.evidence_id for e in scenario.distributable_evidence)
            for rotation in range(3):
                allocation = cyclic_allocation(scenario, participants, rotation=rotation)
                validate_allocation(scenario, allocation)
                assert allocation == explicit_allocation(scenario, participants, {
                    p: (ids[(i + rotation) % 3],) for i, p in enumerate(participants)
                })
                assert InformationAllocation.model_validate_json(allocation.model_dump_json()) == allocation
                for i, participant in enumerate(participants):
                    shared = project_information(scenario, allocation,
                        participant_id=participant, information_mode='shared')
                    private = project_information(scenario, allocation,
                        participant_id=participant, information_mode='distributed')
                    assert shared.available_evidence == scenario.distributable_evidence
                    assert private.available_evidence == (scenario.distributable_evidence[(i + rotation) % 3],)
                    assert shared.public_evidence == private.public_evidence == scenario.public_evidence
                    assert ParticipantInformation.model_validate_json(private.model_dump_json()) == private
            assert scenario_topic(scenario) == (
                scenario.title + '\\n\\n' + scenario.public_background + '\\n\\n' + scenario.objective
            )
            try:
                explicit_allocation(scenario, participants, dict.fromkeys(participants, ()))
            except ValueError:
                pass
            else:
                raise AssertionError('incomplete evidence allocation was accepted')
    """)
