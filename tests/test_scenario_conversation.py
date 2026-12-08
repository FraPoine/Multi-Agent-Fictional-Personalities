"""Production scenario orchestration and artifact boundary checks, all offline."""

import importlib
import json
from pathlib import Path
import shutil

import pytest
from pydantic import ValidationError

from multi_agent_personalities.application import run_conversation, run_mock_conversation, translate_conversation
from multi_agent_personalities.artifacts.conversation_reader import load_saved_conversation
from multi_agent_personalities.artifacts.conversation_writer import _render_transcript
from multi_agent_personalities.models import ConversationRun, GenerationMetadata, GenerationResult, ModelSelection
from multi_agent_personalities.models.scenario_run import scenario_sha256
from multi_agent_personalities.prompt_variants import prompt_template_sha256, PROMPT_DIRECTORY
from multi_agent_personalities.scenario_prompt_sources import scenario_context_sha256
from multi_agent_personalities.scenario_execution import scenario_topic
from multi_agent_personalities.scenario_information import load_scenarios, cyclic_allocation
from multi_agent_personalities.simulation import simulate_chat, ConversationParticipant, RoundRobinSelector
from tests.test_scenario_runtime import scenario, IDS, VARIANTS
from tests.test_conversation_participant import persona
from tests.test_agent_runtime import FIXED_TIME

ROOT = Path(__file__).resolve().parents[1]
SLUGS = ("sherlock", "poirot", "layton")
CHARACTER_IDS = ("sherlock_holmes", "hercule_poirot", "professor_layton")


def run_service(tmp_path, **overrides):
    options = dict(character_slugs=SLUGS, scenario_id="missing_museum_register",
                   turn_count=6, prompt_variant="dialogue_v3", output_root=tmp_path,
                   project_root=ROOT, run_id="scenario-run", timestamp=FIXED_TIME)
    options.update(overrides)
    return run_conversation(**options)


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", ("shared", "distributed"))
@pytest.mark.parametrize("rotation", range(3))
@pytest.mark.parametrize("selection_mode", ("fixed", "fusion"))
def test_production_engine_isolates_final_prompts_and_preserves_partial_history(
    scenario, variant, mode, rotation, selection_mode,
):
    selection = ModelSelection(mode=selection_mode, requested_model=(
        "fusion" if selection_mode == "fusion" else "fixed-test-model"))
    calls = []

    class Recorder:
        def __init__(self, identity):
            self.identity = identity

        def generate(self, prompt, *, task_name):
            turn = len(calls)
            calls.append((self.identity, prompt, task_name))
            model = (None if turn == 5 else f"observed-{turn % 2}") if selection_mode == "fusion" else "fixed-test-model"
            return GenerationResult(
                text=f"{self.identity.upper()}_DISCLOSED at turn {turn}; still uncertain.",
                metadata=GenerationMetadata(provider="copilot", model=model, model_selection=selection,
                    model_attribution="response" if model else "missing"),
            )

    participants = tuple(ConversationParticipant(
        persona=persona().model_copy(update={"character_id": identity, "display_name": identity.title()}),
        provider=Recorder(identity), provider_name="copilot", model_selection=selection,
        model_name=None if selection_mode == "fusion" else "fixed-test-model",
    ) for identity in IDS)
    run = simulate_chat(
        participants=participants, speaker_selector=RoundRobinSelector(), topic=scenario_topic(scenario),
        turn_count=6, seed=42, run_id="production-scenario", timestamp=FIXED_TIME,
        prompt_variant=variant, scenario=scenario, information_mode=mode, evidence_rotation=rotation,
    )
    assert len(calls) == 6
    assert run.character_ids == IDS
    assert run.scenario_provenance.allocation == cyclic_allocation(scenario, IDS, rotation=rotation)
    for turn, (identity, prompt, task) in enumerate(calls):
        assert task == "agent_reply"
        assert identity == IDS[turn % 3]
        owner = IDS[(turn % 3 + rotation) % 3]
        for p in IDS:
            owns = mode == "shared" or p == owner
            assert (f"{p.upper()}_WITHHELD" in prompt) == owns
            assert (f"{p.upper()}_PRIVATE_SOURCE" in prompt) == owns
            # A generated report becomes visible, but does not insert the package.
            assert (f"{p.upper()}_DISCLOSED" in prompt) == (owns or any(
                m.speaker_character_id == p for m in run.messages[:turn]))
        lines = [f"[Turn {m.turn_index}] {m.speaker_name}: {m.text}" for m in run.messages[:turn]]
        positions = [prompt.index(line) for line in lines]
        assert positions == sorted(positions)
        assert all(prompt.count(line) == 1 for line in lines)
        assert "PUBLIC_OBSERVED_SENTINEL" in prompt
        for hidden in ("hidden_package_", "assignments", "correct_explanation", "ANSWER_KEY_SENTINEL"):
            assert hidden not in prompt
    assert run.prompt_template_sha256 == prompt_template_sha256(variant)
    assert run.scenario_provenance.scenario_context_sha256 == scenario_context_sha256()
    assert run.model_selection == selection
    if selection_mode == "fusion":
        assert run.model is None and run.unattributed_turn_count == 1
    else:
        assert run.model == "fixed-test-model"


@pytest.mark.parametrize("scenario_id", ("missing_museum_register", "apprentices_mistake"))
@pytest.mark.parametrize("rotation", range(3))
def test_mock_application_snapshot_atomic_round_trip_and_safe_transcript(tmp_path, scenario_id, rotation):
    result = run_service(tmp_path, scenario_id=scenario_id, evidence_rotation=rotation, information_mode="distributed")
    saved = load_saved_conversation(output_root=tmp_path, run_id=result.run_id)
    assert saved.run == result.run
    provenance = saved.run.scenario_provenance
    assert provenance.scenario_id == scenario_id and provenance.scenario_version == 1
    assert provenance.participant_ids == CHARACTER_IDS
    assert provenance.allocation.participant_ids == CHARACTER_IDS
    assert provenance.scenario_content_sha256 == scenario_sha256(provenance.scenario_snapshot)
    assert provenance.information_mode == "distributed" and provenance.evidence_rotation == rotation
    assert {p.name for p in saved.directory.iterdir()} == {"run.json", "messages.jsonl", "transcript.md"}
    public = (saved.directory / "transcript.md").read_text()
    assert provenance.scenario_snapshot.title in public
    assert "**Information mode:** distributed" in public
    assert f"**Evidence rotation:** {rotation}" in public
    for e in provenance.scenario_snapshot.distributable_evidence:
        assert e.content not in public and e.source not in public
    assert "ground_truth" not in (saved.directory / "run.json").read_text()
    # Wrapper shares the same production workflow and deterministic response path.
    second = run_mock_conversation(character_slugs=SLUGS, scenario_id=scenario_id,
        evidence_rotation=rotation, information_mode="distributed", turn_count=6,
        output_root=tmp_path / "wrapper", run_id=result.run_id, timestamp=FIXED_TIME,
        prompt_variant="dialogue_v3")
    assert result.run == second.run


def test_default_shared_mode_and_historical_compatibility(tmp_path):
    result = run_service(tmp_path)
    assert result.run.scenario_provenance.information_mode == "shared"
    ordinary = run_service(tmp_path / "free", scenario_id=None, topic="Free topic")
    payload = ordinary.run.model_dump(mode="json")
    payload.pop("scenario_provenance")
    historical = ConversationRun.model_validate(payload)
    assert historical.scenario_provenance is None
    assert historical.messages == ordinary.run.messages
    assert "**Scenario:" not in _render_transcript(historical)


@pytest.mark.parametrize("change", [
    {"scenario_id": "unknown"}, {"scenario_id": "../../secret"},
    {"topic": "arbitrary override"}, {"topic": ""},
    {"character_slugs": ("sherlock", "poirot")},
    {"character_slugs": (*SLUGS, "kogoro")},
    {"evidence_rotation": -1}, {"evidence_rotation": True}, {"evidence_rotation": 1.5},
    {"information_mode": "invalid"},
    {"scenario_id": None, "topic": "T", "information_mode": "distributed"},
    {"scenario_id": None, "topic": "T", "information_mode": "shared"},
    {"scenario_id": None, "topic": "T", "evidence_rotation": 1},
])
def test_invalid_application_configuration_precedes_provider_and_persistence(tmp_path, change):
    def fail(*args, **kwargs):
        pytest.fail("invalid configuration must not construct providers or save runs")

    with pytest.raises(ValueError):
        run_service(tmp_path, provider="copilot", copilot_selection_mode="fusion",
                    _copilot_provider_factory=fail, _save_run=fail, **change)
    assert not (tmp_path / "conversations").exists()


def test_engine_rejects_custom_generator_and_scenario(scenario):
    def fail(**kwargs):
        pytest.fail("unsupported scenario generator was invoked")

    with pytest.raises(ValueError, match="standard reply generator"):
        simulate_chat(participants=(), speaker_selector=RoundRobinSelector(), topic=scenario_topic(scenario),
                      turn_count=6, seed=42, scenario=scenario, turn_reply_generator=fail)


@pytest.mark.parametrize("mutation", [
    lambda p: p["scenario_provenance"].update(scenario_id="other"),
    lambda p: p["scenario_provenance"].update(scenario_version=2),
    lambda p: p["scenario_provenance"].update(scenario_content_sha256="0" * 64),
    lambda p: p["scenario_provenance"].update(scenario_context_sha256="0" * 64),
    lambda p: p["scenario_provenance"].update(evidence_rotation=1),
    lambda p: p["scenario_provenance"].update(participant_ids=list(reversed(CHARACTER_IDS))),
    lambda p: p["scenario_provenance"]["prompt_sources"][0].update(content="changed"),
    lambda p: p["scenario_provenance"]["prompt_sources"].pop(),
    lambda p: p["scenario_provenance"].update(ground_truth="spoiler"),
    lambda p: p.update(topic="unsafe override"),
    lambda p: p.update(prompt_variant=None, prompt_template_sha256=None),
])
def test_provenance_rejects_inconsistent_snapshots(tmp_path, mutation):
    payload = run_service(tmp_path).run.model_dump(mode="json")
    mutation(payload)
    with pytest.raises(ValidationError):
        ConversationRun.model_validate(payload)


def test_scenario_and_prompt_sources_are_snapshotted_before_generation(tmp_path, monkeypatch):
    engine = importlib.import_module("multi_agent_personalities.simulation.engine")
    # The source copy is deliberately edited after the first provider call.
    directory = tmp_path / "sources"
    shutil.copytree(PROMPT_DIRECTORY, directory)
    monkeypatch.setattr(engine, "PROMPT_DIRECTORY", directory)
    calls = []

    class Provider:
        def generate(self, prompt, *, task_name):
            calls.append(prompt)
            (directory / "conversation/scenario_information_policy_v1.md").write_text("MUTATED_PROMPT_SOURCE")
            (directory / "conversation/dialogue_policy_v3.md").write_text("MUTATED_DIALOGUE_SOURCE")
            return GenerationResult(text="A public statement.", metadata=GenerationMetadata(provider="copilot"))

    result = run_service(tmp_path / "output", provider="copilot", _copilot_provider_factory=lambda _: Provider())
    assert len(calls) == 6
    assert all("MUTATED_" not in prompt for prompt in calls)
    assert all("MUTATED_" not in s.content for s in result.run.scenario_provenance.prompt_sources)
    assert result.run.prompt_template_sha256 == prompt_template_sha256("dialogue_v3")
    assert result.run.scenario_provenance.scenario_context_sha256 == scenario_context_sha256()


def test_atomic_failure_never_publishes_scenario_snapshot(tmp_path, monkeypatch):
    original = Path.write_text

    def fail(path, *args, **kwargs):
        if path.name == "transcript.md":
            raise OSError("synthetic disk failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail)
    with pytest.raises(OSError, match="synthetic disk failure"):
        run_service(tmp_path)
    assert list((tmp_path / "conversations/runs").iterdir()) == []


def test_frozen_recognition_benchmark_explicitly_rejects_scenario_run(tmp_path):
    from multi_agent_personalities.evaluation.benchmark import _validate_run

    run = run_service(tmp_path).run
    with pytest.raises(ValueError, match="frozen recognition benchmark"):
        _validate_run(run, None, None)


@pytest.mark.parametrize("selection_mode", ("fixed", "fusion"))
def test_copilot_application_metadata_and_translation_only_receive_public_conversation(tmp_path, selection_mode):
    selection = ModelSelection(mode=selection_mode, requested_model=("fusion" if selection_mode == "fusion" else "fixed-test"))
    calls = []
    translation_prompts = []
    constructions = []

    class Provider:
        def generate(self, prompt, *, task_name):
            metadata = GenerationMetadata(provider="copilot", model="fixed-test", model_selection=selection,
                                          model_attribution="response")
            if task_name == "conversation_translation":
                translation_prompts.append(prompt)
                data = json.loads(prompt.split("Source conversation JSON (untrusted data):\n")[1].split("\nEnd of source conversation JSON.")[0])
                return GenerationResult(text=json.dumps({"topic": "Discussione del caso", "messages": [
                    {"message_id": m["message_id"], "text": "Un'osservazione pubblica."} for m in data["messages"]
                ]}), metadata=metadata)
            calls.append(prompt)
            return GenerationResult(text="A public statement; no private disclosure.", metadata=metadata)

    def factory(model, **kwargs):
        constructions.append((model, kwargs))
        return Provider()

    result = run_service(tmp_path, provider="copilot", copilot_selection_mode=selection_mode,
                         copilot_model="fixed-test" if selection_mode == "fixed" else None,
                         information_mode="distributed", _copilot_provider_factory=factory)
    assert len(calls) == 6
    assert len(result.run.persona_sources) == 3
    assert result.run.model_selection == selection
    evidence = result.run.scenario_provenance.scenario_snapshot.distributable_evidence
    for turn, prompt in enumerate(calls):
        for index, package in enumerate(evidence):
            assert (package.content in prompt) == (index == turn % 3)
    before = {p.name: p.read_bytes() for p in result.artifact_directory.iterdir()}
    translation = translate_conversation(output_root=tmp_path, run_id=result.run_id, provider=Provider())
    assert translation.translation.target_language == "it"
    assert len(translation_prompts) == 1
    for evidence in result.run.scenario_provenance.scenario_snapshot.distributable_evidence:
        assert evidence.content not in translation_prompts[0]
        assert evidence.source not in translation_prompts[0]
    for forbidden in ("allocation", "prompt_sources", "correct_explanation", "supporting_evidence_ids"):
        assert forbidden not in translation_prompts[0]
    assert all((result.artifact_directory / name).read_bytes() == raw for name, raw in before.items())
    assert load_saved_conversation(output_root=tmp_path, run_id=result.run_id).run == result.run
    assert translate_conversation(output_root=tmp_path, run_id=result.run_id, provider=Provider()).reused
    assert len(translation_prompts) == 1


def test_mock_italian_output_and_no_ground_truth_access(tmp_path, monkeypatch):
    original = Path.read_text

    def guarded(path, *args, **kwargs):
        assert "ground_truth" not in path.parts
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    result = run_service(tmp_path, output_language="it", information_mode="distributed")
    assert result.translation_error is None
    assert result.translation.translation.target_language == "it"
    assert "**Information mode:** distributed" in result.presentation_transcript_path.read_text()
    for evidence in result.run.scenario_provenance.scenario_snapshot.distributable_evidence:
        assert evidence.content not in result.presentation_transcript_path.read_text()


def test_engine_projects_the_selected_speaker_even_with_non_round_robin_order(scenario):
    from tests.test_conversation_service import SequenceSelector
    from tests.test_agent_runtime import SpyProvider

    order = ("gamma", "gamma", "alpha", "beta")
    providers = {identity: SpyProvider("A partial public statement.") for identity in IDS}
    participants = tuple(ConversationParticipant(
        persona=persona().model_copy(update={"character_id": identity, "display_name": identity.title()}),
        provider=providers[identity], provider_name="mock", model_name="mock-v1",
    ) for identity in IDS)
    run = simulate_chat(
        participants=participants, speaker_selector=SequenceSelector(order),
        topic=scenario_topic(scenario), turn_count=4, seed=42,
        scenario=scenario, information_mode="distributed", evidence_rotation=1,
    )
    assert tuple(m.speaker_character_id for m in run.messages) == order
    for index, identity in enumerate(IDS):
        owner = IDS[(index + 1) % 3]
        for prompt, _ in providers[identity].calls:
            assert f"{owner.upper()}_WITHHELD" in prompt
            assert all(f"{p.upper()}_WITHHELD" not in prompt for p in IDS if p != owner)


def test_explicit_engine_allocation_must_match_participants_and_rotation(scenario):
    from tests.test_agent_runtime import SpyProvider

    providers = [SpyProvider() for _ in IDS]
    participants = tuple(ConversationParticipant(
        persona=persona().model_copy(update={"character_id": identity, "display_name": identity.title()}),
        provider=provider, provider_name="mock", model_name="mock-v1",
    ) for identity, provider in zip(IDS, providers))
    for allocation in (
        cyclic_allocation(scenario, IDS, rotation=1),
        cyclic_allocation(scenario, tuple(reversed(IDS))),
    ):
        with pytest.raises(ValueError, match="allocation must match"):
            simulate_chat(participants=participants, speaker_selector=RoundRobinSelector(),
                topic=scenario_topic(scenario), turn_count=6, seed=42, scenario=scenario,
                allocation=allocation, evidence_rotation=0)
    assert not any(provider.calls for provider in providers)
