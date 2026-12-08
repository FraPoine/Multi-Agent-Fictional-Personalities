"""Inspect final provider inputs, without production orchestration or live calls."""

from hashlib import sha256
from pathlib import Path
import shutil

import pytest

from multi_agent_personalities.agent_runtime import generate_reply
from multi_agent_personalities.agent_runtime.scenario_context import (
    CONTEXT_TEMPLATES, INFORMATION_POLICIES, PROMPT_DIRECTORY,
    SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION, scenario_context_sha256,
)
from multi_agent_personalities.models import GenerationMetadata, ModelSelection, TokenUsage
from multi_agent_personalities.models.scenario import Scenario
from multi_agent_personalities.prompt_variants import prompt_template_sha256
from multi_agent_personalities.scenario_information import cyclic_allocation, project_information
from multi_agent_personalities.simulation.participant import ConversationParticipant, generate_participant_reply
from tests.test_agent_runtime import SpyProvider, FIXED_TIME, make_message
from tests.test_conversation_participant import persona, CountingMockProvider, response_file

VARIANTS = ("baseline_v1", "dialogue_v2", "dialogue_v3")
IDS = ("alpha", "beta", "gamma")
# Captured from the Task 1 checkpoint's unmodified runtime, not a second render
# of the implementation under test. These pin the entire final provider prompt.
LEGACY_PROMPT_HASHES = {
    "baseline_v1": "891db7202ca6916423bd685f7f2685a88a2fa8c7a4e4c0e8e3f8416061807b9b",
    "dialogue_v2": "caa5b3c4ec49ca5799c927ff70466fb90a92eec5c8662c5be9b0eac600d04202",
    "dialogue_v3": "fe1b225c2053d584fbec4689923a98a12fbd899512588c93c0ba04b8d2801020",
}


@pytest.fixture
def scenario():
    return Scenario(
        scenario_id="runtime_secret_scenario_id", version=1, title="Synthetic test",
        public_background="BACKGROUND_SENTINEL: an object is missing.",
        objective="OBJECTIVE_SENTINEL: compare explanations without inventing actions.",
        hypotheses=(
            {"hypothesis_id": "hidden_hypothesis_1", "explanation": "HYPOTHESIS_ONE: transfer"},
            {"hypothesis_id": "hidden_hypothesis_2", "explanation": "HYPOTHESIS_TWO: theft"},
        ),
        public_evidence=({"evidence_id": "hidden_public_id", "content": "PUBLIC_OBSERVED_SENTINEL",
                          "source": "PUBLIC_SOURCE_SENTINEL"},),
        distributable_evidence=tuple(
            {"evidence_id": f"hidden_package_{p}",
             "content": f"Observed: {p.upper()}_DISCLOSED. Testimony: {p.upper()}_WITHHELD; uncertain.",
             "source": f"{p.upper()}_PRIVATE_SOURCE"} for p in IDS
        ),
    )


def context_for(scenario, participant="alpha", mode="distributed", rotation=0):
    return project_information(scenario, cyclic_allocation(scenario, IDS, rotation=rotation),
                               participant_id=participant, information_mode=mode)


def reply(provider, *, variant="baseline_v1", context=None, **overrides):
    arguments = dict(
        persona=persona(), history=(), topic="A fixed synthetic topic.",
        run_id="run_001", turn_index=0, provider=provider, provider_name="mock",
        model_name="mock-v1", timestamp=FIXED_TIME, prompt_variant=variant,
        scenario_context=context,
    )
    arguments.update(overrides)
    return generate_reply(**arguments)


@pytest.mark.parametrize("variant", VARIANTS)
def test_absent_context_final_prompt_is_byte_identical_to_task1(variant):
    provider = SpyProvider()
    history = [make_message(turn_index=0, speaker_name="Beta",
                           text="A literal claim: {{ 7 * 7 }} {topic} {% invalid %}.")]
    reply(provider, variant=variant, history=history, turn_index=1)
    assert len(provider.calls) == 1
    assert sha256(provider.calls[0][0].encode()).hexdigest() == LEGACY_PROMPT_HASHES[variant]
    assert "Scenario information-sharing policy" not in provider.calls[0][0]


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", ("shared", "distributed"))
@pytest.mark.parametrize("rotation", range(3))
def test_final_prompts_enforce_initial_visibility(scenario, variant, mode, rotation):
    context = context_for(scenario, mode=mode, rotation=rotation)
    original = context.model_dump_json()
    provider = SpyProvider()
    result = reply(provider, variant=variant, context=context)
    assert len(provider.calls) == 1
    prompt, task = provider.calls[0]
    assert task == "agent_reply"
    assert result.text == provider.result.text
    assert result.generation_metadata is provider.result.metadata
    assert context.model_dump_json() == original
    assert persona().description in prompt
    for value in (scenario.public_background, scenario.objective, "PUBLIC_OBSERVED_SENTINEL",
                  "PUBLIC_SOURCE_SENTINEL", "HYPOTHESIS_ONE: transfer", "HYPOTHESIS_TWO: theft"):
        assert value in prompt
    assert "### Scenario background" in prompt
    assert "### Investigation objective" in prompt
    assert "### Candidate hypotheses" in prompt
    assert "### Public evidence" in prompt
    assert "### Additional initially available evidence" in prompt
    for index, evidence in enumerate(scenario.distributable_evidence):
        expected = mode == "shared" or index == rotation
        assert (evidence.content in prompt) == expected
        assert (evidence.source in prompt) == expected
    assert ("Private information initially available to you:" in prompt) == (mode == "distributed")
    assert ("Information initially available to all participants:" in prompt) == (mode == "shared")
    for internal in (scenario.scenario_id, "hidden_package_", "hidden_hypothesis_", "hidden_public_id",
                     "assignments", "distributable_evidence_ids", "correct_explanation", "evidence_rationale"):
        assert internal not in prompt
    # Orthogonal extension retains the entire original dialogue prompt as prefix.
    legacy = SpyProvider()
    reply(legacy, variant=variant)
    assert prompt.startswith(legacy.calls[0][0] + "\n## Initial scenario information")


@pytest.mark.parametrize("variant", VARIANTS)
def test_shared_and_distributed_evidence_wording_and_sources_identical(scenario, variant):
    prompts = []
    for mode in ("distributed", "shared"):
        provider = SpyProvider()
        reply(provider, variant=variant, context=context_for(scenario, mode=mode))
        prompts.append(provider.calls[0][0])
    evidence = scenario.distributable_evidence[0]
    for prompt in prompts:
        assert evidence.content + "\n\nSource: " + evidence.source in prompt


@pytest.mark.parametrize("variant", VARIANTS)
def test_context_identity_mismatch_fails_before_generation(scenario, variant):
    provider = SpyProvider()
    with pytest.raises(ValueError, match="must match the generating character"):
        reply(provider, variant=variant, context=context_for(scenario, "beta"))
    assert not provider.calls


@pytest.mark.parametrize("wrong_context", ("scenario", "allocation", "dict", "truth"))
def test_runtime_rejects_non_projection_inputs(scenario, wrong_context):
    from multi_agent_personalities.evaluation.scenario_ground_truth import ScenarioGroundTruth

    contexts = {
        "scenario": scenario,
        "allocation": cyclic_allocation(scenario, IDS),
        "dict": context_for(scenario).model_dump(),
        "truth": ScenarioGroundTruth(
            scenario_id=scenario.scenario_id, scenario_version=1,
            correct_hypothesis_id="hidden_hypothesis_1", correct_explanation="ANSWER_KEY_SENTINEL",
            supporting_evidence_ids=("hidden_package_alpha",), evidence_rationale="SOLUTION_REASON_SENTINEL",
        ),
    }
    provider = SpyProvider()
    with pytest.raises(ValueError, match="must be a ParticipantInformation"):
        reply(provider, context=contexts[wrong_context])
    assert not provider.calls


@pytest.mark.parametrize("variant", VARIANTS)
def test_scenario_and_history_template_syntax_remains_literal(scenario, variant):
    data = scenario.model_dump()
    syntax = "{{ 6 * 7 }} {topic} {conversation_history} {% include 'secret' %} {% broken %}"
    data["public_background"] += syntax
    data["objective"] += syntax
    for h in data["hypotheses"]:
        h["explanation"] += syntax
    for e in data["public_evidence"] + data["distributable_evidence"]:
        e["content"] += syntax
        e["source"] += syntax
    context = context_for(Scenario.model_validate(data))
    provider = SpyProvider()
    history = [make_message(turn_index=0, speaker_name="Beta", text="HISTORY_DATA: " + syntax)]
    reply(provider, variant=variant, context=context, history=history, turn_index=1)
    prompt = provider.calls[0][0]
    assert context.public_background in prompt
    assert context.objective in prompt
    assert all(h.explanation in prompt for h in context.hypotheses)
    for e in context.public_evidence + context.available_evidence:
        assert e.content in prompt and e.source in prompt
    assert "[Turn 0] Beta: HISTORY_DATA: " + syntax in prompt
    assert "42" not in prompt


@pytest.mark.parametrize("variant", VARIANTS)
def test_natural_partial_disclosure_through_complete_public_history(scenario, variant):
    history = []
    calls = []
    contexts = {p: context_for(scenario, p) for p in IDS}
    for turn in range(6):
        identity = IDS[turn % 3]
        # Ordinary generated messages contain only part of each package.
        text = f"Turn {turn}: I report {identity.upper()}_DISCLOSED; what do you think?"
        provider = SpyProvider(text)
        actor = persona().model_copy(update={"character_id": identity, "display_name": identity.title()})
        participant = ConversationParticipant(persona=actor, provider=provider,
                                              provider_name="mock", model_name="mock-v1")
        snapshot = tuple(history)
        message = generate_participant_reply(
            participant=participant, history=snapshot, topic="Discuss the scenario.",
            run_id="run_001", turn_index=turn, timestamp=FIXED_TIME,
            prompt_variant=variant, scenario_context=contexts[identity],
        )
        assert len(provider.calls) == 1
        prompt = provider.calls[0][0]
        previous_lines = [f"[Turn {m.turn_index}] {m.speaker_name}: {m.text}" for m in snapshot]
        positions = [prompt.index(line) for line in previous_lines]
        assert positions == sorted(positions)
        assert all(prompt.count(line) == 1 for line in previous_lines)
        for p in IDS:
            if p == identity:
                assert f"{p.upper()}_WITHHELD" in prompt
            else:
                assert f"{p.upper()}_WITHHELD" not in prompt
                assert f"{p.upper()}_PRIVATE_SOURCE" not in prompt
                assert (f"{p.upper()}_DISCLOSED" in prompt) == any(
                    m.speaker_character_id == p for m in snapshot)
        assert message.text == text  # No forced disclosure or generated-text rewriting.
        assert message.message_id == f"run_001_message_{turn:04d}"
        assert message.speaker_character_id == identity
        assert message.turn_index == turn
        assert tuple(history) == snapshot
        history.append(message)
        calls.extend(provider.calls)
    assert len(calls) == 6


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("selection_mode", ("fixed", "fusion"))
def test_selection_policy_and_generation_metadata_unchanged(scenario, variant, selection_mode):
    selection = ModelSelection(mode=selection_mode, requested_model=(
        "fusion" if selection_mode == "fusion" else "fixed-test-model"))
    metadata = GenerationMetadata(
        provider="copilot", model="fixed-test-model", model_selection=selection,
        model_attribution="response", usage=TokenUsage(input_tokens=42, output_tokens=8),
        request_id="offline-request", finish_reason="completed", latency_ms=3.0,
    )
    provider = SpyProvider(metadata=metadata)
    message = reply(provider, variant=variant, context=context_for(scenario),
                    provider_name="copilot", model_selection=selection,
                    model_name=None if selection_mode == "fusion" else "fixed-test-model")
    assert len(provider.calls) == 1
    assert message.generation_metadata is metadata
    assert message.model == metadata.model
    assert message.text == provider.result.text


@pytest.mark.parametrize("variant", VARIANTS)
def test_real_mock_provider_remains_deterministic(scenario, variant, tmp_path):
    provider = CountingMockProvider(response_file(tmp_path))
    plain = reply(provider, variant=variant)
    extended = reply(provider, variant=variant, context=context_for(scenario))
    assert plain == extended
    assert provider.calls == 2


def test_runtime_reads_only_prompt_sources(scenario, monkeypatch):
    original = Path.read_text

    def guarded_read(path, *args, **kwargs):
        assert "ground_truth" not in path.parts
        assert "configs" not in path.parts
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read)
    provider = SpyProvider()
    reply(provider, context=context_for(scenario))
    assert len(provider.calls) == 1


def test_fingerprint_matches_manifest_and_raw_bytes(tmp_path):
    directory = tmp_path / "prompts"
    shutil.copytree(PROMPT_DIRECTORY, directory)
    digest = sha256()
    sources = (CONTEXT_TEMPLATES[SCENARIO_CONTEXT_VERSION], INFORMATION_POLICIES[SCENARIO_POLICY_VERSION])
    for name in sources:
        for value in (name.encode(), (directory / name).read_bytes()):
            digest.update(len(value).to_bytes(8, "big") + value)
    original = scenario_context_sha256()
    assert original == digest.hexdigest() == scenario_context_sha256(template_directory=directory)
    assert original == scenario_context_sha256()
    for name in sources:
        target = directory / name
        before = target.read_bytes()
        target.write_bytes(before + b"\n")
        assert scenario_context_sha256(template_directory=directory) != original
        for variant in VARIANTS:
            assert prompt_template_sha256(variant, directory) == prompt_template_sha256(variant)
        target.write_bytes(before)
    (directory / "conversation/dialogue_policy_v3.md").write_text("Changed dialogue policy")
    assert scenario_context_sha256(template_directory=directory) == original


@pytest.mark.parametrize("argument", ({"context_version": "unknown"}, {"policy_version": "unknown"}))
def test_fingerprint_rejects_unknown_versions(argument):
    with pytest.raises(ValueError, match="unsupported scenario"):
        scenario_context_sha256(**argument)


def test_delegation_rejects_context_for_another_participant(scenario):
    provider = SpyProvider()
    participant = ConversationParticipant(persona=persona(), provider=provider, provider_name="mock")
    with pytest.raises(ValueError, match="must match the generating character"):
        generate_participant_reply(
            participant=participant, history=(), topic="Discuss the scenario.",
            run_id="run_001", turn_index=0, timestamp=FIXED_TIME,
            scenario_context=context_for(scenario, "beta"),
        )
    assert not provider.calls


@pytest.mark.parametrize("attribution", ("missing", "ambiguous"))
def test_fusion_without_observed_model_preserves_unknown_attribution(scenario, attribution):
    selection = ModelSelection(mode="fusion", requested_model="fusion")
    metadata = GenerationMetadata(provider="copilot", model_selection=selection,
                                  model_attribution=attribution)
    provider = SpyProvider(metadata=metadata)
    message = reply(provider, context=context_for(scenario), provider_name="copilot",
                    model_name=None, model_selection=selection)
    assert len(provider.calls) == 1
    assert message.model is None
    assert message.generation_metadata is metadata


def test_scenario_extension_does_not_weaken_fusion_policy_validation(scenario):
    expected = ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="high")
    reported = ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="standard")
    provider = SpyProvider(metadata=GenerationMetadata(
        provider="copilot", model_selection=reported, model_attribution="missing"))
    with pytest.raises(ValueError, match="selection policy"):
        reply(provider, context=context_for(scenario), provider_name="copilot",
              model_name=None, model_selection=expected)
    assert len(provider.calls) == 1


def test_source_is_optional_and_empty_evidence_is_explicit(scenario):
    data = context_for(scenario).model_dump()
    data["public_evidence"][0]["source"] = None
    data["available_evidence"] = ()
    from multi_agent_personalities.models.scenario import ParticipantInformation

    provider = SpyProvider()
    reply(provider, context=ParticipantInformation.model_validate(data))
    prompt = provider.calls[0][0]
    assert "PUBLIC_OBSERVED_SENTINEL" in prompt
    assert "PUBLIC_SOURCE_SENTINEL" not in prompt
    assert "Source: None" not in prompt
    assert "No additional initial evidence supplied." in prompt
