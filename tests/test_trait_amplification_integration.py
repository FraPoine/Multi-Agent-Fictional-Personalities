"""Offline production integration, source capture and persisted boundary checks."""

from datetime import datetime, timezone
from hashlib import sha256
import importlib
import json
from pathlib import Path
import shutil

import pytest
from pydantic import ValidationError
import yaml

from multi_agent_personalities.application import run_conversation, run_mock_conversation, translate_conversation
from multi_agent_personalities.application.conversation_service import _load_personas
from multi_agent_personalities.artifacts.conversation_reader import load_saved_conversation
from multi_agent_personalities.behavioral_profiles import load_behavioral_profiles
from multi_agent_personalities.behavioral_prompt_sources import behavioral_profile_sha256, behavioral_template_sha256
from multi_agent_personalities.models import ConversationRun, GenerationMetadata, GenerationResult, ModelSelection
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile
from multi_agent_personalities.models.behavioral_run import CapturedPersona
from multi_agent_personalities.models.scenario_run import source_sha256
from multi_agent_personalities.prompt_variants import prompt_template_sha256
from multi_agent_personalities.simulation import ConversationParticipant, simulate_chat, RoundRobinSelector
from tests.test_agent_runtime import SpyProvider
from tests.test_conversation_service import SequenceSelector
from tests.test_fusion_conversation import offline_factory

ROOT = Path(__file__).resolve().parents[1]
SLUGS = ("sherlock", "poirot", "layton")
IDS = ("sherlock_holmes", "hercule_poirot", "professor_layton")
VARIANTS = ("baseline_v1", "dialogue_v2", "dialogue_v3")
NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)


def service(output, **overrides):
    factory, _, _ = offline_factory(("observed",) * 6)
    options = dict(character_slugs=SLUGS, topic="Compatibility topic.", turn_count=6,
                   provider="copilot", copilot_selection_mode="fusion",
                   trait_amplification="behavioral_v1", run_id="amplified-run", timestamp=NOW,
                   output_root=output, project_root=ROOT, _copilot_provider_factory=factory)
    options.update(overrides)
    return run_conversation(**options)


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode,rotation", [("traditional", 0), ("shared", 0), ("distributed", 0), ("distributed", 1), ("distributed", 2)])
@pytest.mark.parametrize("non_round_robin", (False, True))
@pytest.mark.parametrize("selection_mode", ("fixed", "fusion"))
def test_amplified_standard_pipeline_and_speaker_owned_inputs(tmp_path, variant, mode, rotation, non_round_robin, selection_mode):
    selection = ModelSelection(mode=selection_mode, requested_model="fusion" if selection_mode == "fusion" else "fixed-test-model")
    factory, calls, _ = offline_factory(("fixed-test-model",) * 6, selection=selection)
    order = (IDS[2], IDS[2], IDS[0], IDS[1], IDS[0], IDS[1]) if non_round_robin else IDS * 2
    result = service(tmp_path, prompt_variant=variant, copilot_selection_mode=selection_mode,
                     copilot_model="fixed-test-model" if selection_mode == "fixed" else None,
                     _copilot_provider_factory=factory,
                     speaker_selector=SequenceSelector(order),
                     **({} if mode == "traditional" else {
                         "topic": None, "scenario_id": "missing_museum_register",
                         "information_mode": mode, "evidence_rotation": rotation,
                     }))
    run = result.run
    assert len(calls) == 6
    assert tuple(m.speaker_character_id for m in run.messages) == order
    assert run.trait_amplification == "behavioral_v1"
    assert run.model_selection == selection
    assert run.prompt_template_sha256 == prompt_template_sha256(variant)
    amp = run.amplification_provenance
    assert amp.mechanism_version == "behavioral_amplification_v1"
    assert amp.amplification_template_sha256 == behavioral_template_sha256()
    assert tuple(b.character_id for b in amp.bindings) == IDS
    profiles = {b.character_id: b.profile_snapshot for b in amp.bindings}
    for i, binding in enumerate(amp.bindings):
        assert binding.profile_content_sha256 == behavioral_profile_sha256(binding.profile_snapshot)
        assert binding.persona_snapshot.content.encode() == (ROOT / run.persona_sources[i].path).read_bytes()
    for turn, (prompt, task) in enumerate(calls):
        assert task == "agent_reply"
        own = profiles[order[turn]]
        for tendency in own.tendencies:
            assert tendency.preferred_behavior in prompt
            assert tendency.authorship.design_interpretation not in prompt
        for other in profiles.values():
            if other != own:
                for tendency in other.tendencies:
                    assert tendency.preferred_behavior not in prompt
        history = [f"[Turn {m.turn_index}] {m.speaker_name}: {m.text}" for m in run.messages[:turn]]
        assert all(prompt.count(line) == 1 for line in history)
        assert [prompt.index(line) for line in history] == sorted(prompt.index(line) for line in history)
        if mode != "traditional":
            scenario = run.scenario_provenance.scenario_snapshot
            for index, evidence in enumerate(scenario.distributable_evidence):
                allowed = mode == "shared" or index == (IDS.index(order[turn]) + rotation) % 3
                assert (evidence.content in prompt) == allowed
                assert (evidence.source in prompt) == allowed
        assert "correct_explanation" not in prompt and "evidence_rationale" not in prompt
    assert load_saved_conversation(output_root=tmp_path, run_id=run.run_id).run == run
    public = result.transcript_path.read_text()
    assert "**Trait Amplification:** behavioral_v1" in public
    assert "behavioral_amplification_v1" in public
    assert "authorship" not in public and "prompt_sources" not in public
    for binding in amp.bindings:
        assert binding.profile_snapshot.tendencies[0].preferred_behavior not in public
        assert binding.persona_snapshot.content not in public


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", ("traditional", "shared", "distributed"))
def test_disabled_canonical_bytes_match_actual_previous_checkpoint(tmp_path, variant, mode):
    golden = json.loads((ROOT / "tests/fixtures/pre_amplification_integration_hashes.json").read_text())
    kwargs = {} if mode == "traditional" else dict(scenario_id="missing_museum_register", information_mode=mode, evidence_rotation=1)
    run = run_mock_conversation(character_slugs=SLUGS, topic="Compatibility topic." if mode == "traditional" else None,
        turn_count=6, prompt_variant=variant, run_id="compatibility-run", timestamp=NOW,
        output_root=tmp_path, trait_amplification="off", **kwargs)
    actual = {p.name: sha256(p.read_bytes()).hexdigest() for p in run.artifact_directory.iterdir()}
    assert actual == golden["sha256"][f"{variant}/{mode}"]
    assert "amplification_provenance" not in run.run.model_dump()
    assert "amplification_provenance" not in run.run.model_dump_json()
    historical = ConversationRun.model_validate_json((run.artifact_directory / "run.json").read_bytes())
    assert historical.trait_amplification == "off" and historical.amplification_provenance is None


@pytest.fixture
def project(tmp_path):
    """Minimal mutable copy of configured inputs, with original Persona bytes."""
    root = tmp_path / "project"
    (root / "configs").mkdir(parents=True)
    shutil.copy(ROOT / "configs/characters.yaml", root / "configs/characters.yaml")
    for entry in yaml.safe_load((ROOT / "configs/characters.yaml").read_text())["characters"]:
        for key in ("corpus_path", "persona_fixture_path", "live_persona_path", "mock_response_fixture_path"):
            if entry.get(key) is not None:
                relative = (ROOT / "configs" / entry[key]).resolve().relative_to(ROOT)
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / relative, target)
    for name in ("behavioral_profiles", "conversation"):
        shutil.copytree(ROOT / "configs" / name, root / "configs" / name)
    shutil.copytree(ROOT / "prompts", root / "prompts")
    return root


@pytest.mark.parametrize("failure", ["mode", "mock", "kogoro", "provider", "profile_missing", "source_path", "source_bytes", "reference"])
def test_application_rejects_incompatible_configuration_before_generation(project, tmp_path, failure):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid inputs constructed provider or persisted a run")

    options = dict(_copilot_provider_factory=forbidden, _save_run=forbidden, project_root=project)
    path = project / "configs/behavioral_profiles/sherlock_holmes_v1.yaml"
    if failure == "mode":
        options["trait_amplification"] = "unknown"
    elif failure == "mock":
        options.update(provider="mock", copilot_selection_mode=None)
    elif failure == "kogoro":
        options["character_slugs"] = ("sherlock", "kogoro")
    elif failure == "provider":
        options["provider"] = "unknown"
    elif failure == "profile_missing":
        path.unlink()
    elif failure == "source_bytes":
        source = project / "outputs/sherlock/sherlock_persona_generated.json"
        source.write_bytes(source.read_bytes() + b"\n")
    else:
        data = yaml.safe_load(path.read_text())
        if failure == "source_path":
            replacement = project / "alternate.json"
            replacement.write_bytes((project / data["source_persona"]["path"]).read_bytes())
            data["source_persona"]["path"] = "alternate.json"
        else:
            data["tendencies"][0]["authorship"]["persona_refs"][0]["quote"] = "Unsupported quotation"
        path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        service(tmp_path / "out", **options)
    assert not (tmp_path / "out/conversations").exists()


def engine_inputs():
    profiles = load_behavioral_profiles()
    captures = tuple(CapturedPersona(character_id=p.character_id, source=p.source_persona,
        content=(ROOT / p.source_persona.path).read_text()) for p in profiles)
    providers = tuple(SpyProvider("A public statement.") for _ in profiles)
    participants = tuple(ConversationParticipant(persona=c.persona(), provider=provider,
                        provider_name="mock") for c, provider in zip(captures, providers))
    return profiles, captures, participants, providers


def engine_run(**overrides):
    profiles, captures, participants, _ = engine_inputs()
    options = dict(participants=participants, speaker_selector=RoundRobinSelector(), topic="T",
                   turn_count=3, seed=42, run_id="engine-amp", timestamp=NOW,
                   trait_amplification="behavioral_v1", behavioral_profiles=profiles,
                   persona_snapshots=captures)
    options.update(overrides)
    return simulate_chat(**options)


@pytest.mark.parametrize("failure", ["missing", "extra", "duplicate", "wrong_type", "identity", "persona_value", "capture_missing", "capture_duplicate", "capture_extra", "off", "custom"])
def test_engine_requires_complete_matching_inputs(failure):
    profiles, captures, participants, providers = engine_inputs()
    options = dict(participants=participants, behavioral_profiles=profiles, persona_snapshots=captures)
    if failure == "missing":
        options["behavioral_profiles"] = profiles[:-1]
    elif failure == "extra":
        options["participants"] = participants[:-1]
    elif failure == "duplicate":
        options["behavioral_profiles"] = profiles + profiles[:1]
    elif failure == "wrong_type":
        options["behavioral_profiles"] = [profiles[0].model_dump()]
    elif failure == "identity":
        data = profiles[0].model_dump()
        data["character_id"] = "other"
        options["behavioral_profiles"] = (BehavioralProfile.model_validate(data), *profiles[1:])
    elif failure == "persona_value":
        participants[0].persona.description = "Same character, different Persona."
    elif failure == "capture_missing":
        options["persona_snapshots"] = captures[:-1]
    elif failure == "capture_duplicate":
        options["persona_snapshots"] = (*captures, captures[0])
    elif failure == "capture_extra":
        options["behavioral_profiles"] = profiles[:-1]
        options["participants"] = participants[:-1]
    elif failure == "off":
        options["trait_amplification"] = "off"
    else:
        options["turn_reply_generator"] = lambda **kwargs: pytest.fail("custom generator invoked")
    with pytest.raises(ValueError):
        engine_run(**options)
    assert all(not p.calls for p in providers)


def test_engine_accepts_reordered_input_profiles_and_selected_subset():
    profiles, captures, participants, providers = engine_inputs()
    run = engine_run(participants=participants[:2], behavioral_profiles=profiles[:2][::-1],
                     persona_snapshots=captures[:2][::-1])
    assert run.character_ids == IDS[:2]
    assert tuple(b.character_id for b in run.amplification_provenance.bindings) == IDS[:2]
    assert len(providers[0].calls) == 2 and len(providers[1].calls) == 1
    assert not providers[2].calls


def test_capture_binds_to_loaded_bytes_even_if_source_changes_before_profile_resolution(project, tmp_path, monkeypatch):
    module = importlib.import_module("multi_agent_personalities.application.conversation_service")
    original = module._load_personas
    source = project / "outputs/sherlock/sherlock_persona_generated.json"
    raw = source.read_bytes()

    def load_then_edit(*args, **kwargs):
        personas = original(*args, **kwargs)
        data = json.loads(raw)
        data["description"] = "SOURCE_CHANGED_AFTER_CAPTURE_SENTINEL"
        source.write_text(json.dumps(data))
        return personas

    monkeypatch.setattr(module, "_load_personas", load_then_edit)
    factory, calls, _ = offline_factory(("observed",) * 6)
    result = service(tmp_path / "out", project_root=project, _copilot_provider_factory=factory)
    binding = result.run.amplification_provenance.bindings[0]
    assert binding.persona_snapshot.content.encode() == raw
    assert result.run.persona_sources[0].sha256 == sha256(raw).hexdigest()
    assert all("SOURCE_CHANGED_AFTER_CAPTURE_SENTINEL" not in prompt for prompt, _ in calls)
    assert load_saved_conversation(output_root=tmp_path / "out", run_id=result.run_id).run == result.run


def test_changed_profile_cannot_bind_to_separately_reread_persona(project, tmp_path, monkeypatch):
    module = importlib.import_module("multi_agent_personalities.application.conversation_service")
    original = module._load_personas

    def load_then_edit(*args, **kwargs):
        personas = original(*args, **kwargs)
        source = project / "outputs/sherlock/sherlock_persona_generated.json"
        raw = source.read_bytes() + b"\n"
        source.write_bytes(raw)
        path = project / "configs/behavioral_profiles/sherlock_holmes_v1.yaml"
        data = yaml.safe_load(path.read_text())
        data["source_persona"]["sha256"] = sha256(raw).hexdigest()
        path.write_text(yaml.safe_dump(data))
        return personas

    monkeypatch.setattr(module, "_load_personas", load_then_edit)
    with pytest.raises(ValueError, match="Incompatible behavioral profile"):
        service(tmp_path / "out", project_root=project,
                _copilot_provider_factory=lambda *a, **k: pytest.fail("invalid binding reached provider"))
    assert not (tmp_path / "out/conversations").exists()


@pytest.mark.parametrize("scenario", (False, True))
def test_all_sources_and_profiles_remain_captured_during_generation(project, tmp_path, monkeypatch, scenario):
    engine = importlib.import_module("multi_agent_personalities.simulation.engine")
    monkeypatch.setattr(engine, "PROMPT_DIRECTORY", project / "prompts")
    selection = ModelSelection(mode="fixed", requested_model="fixed-test-model")
    calls = []

    class MutatingRecorder:
        def generate(self, prompt, *, task_name):
            calls.append(prompt)
            if len(calls) == 1:
                for path in (project / "prompts").rglob("*"):
                    if path.is_file():
                        path.write_text("MUTATED_PROMPT_SOURCE_SENTINEL")
                for path in (project / "configs/behavioral_profiles").glob("*.yaml"):
                    path.write_text("MUTATED_PROFILE_SOURCE_SENTINEL")
                for path in (project / "outputs").rglob("*.json"):
                    path.unlink()
            return GenerationResult(text=f"Public contribution {len(calls)}.",
                metadata=GenerationMetadata(provider="copilot", model="fixed-test-model", model_selection=selection))

    result = service(tmp_path / "out", project_root=project, prompt_variant="dialogue_v3",
        copilot_selection_mode="fixed", copilot_model="fixed-test-model",
        _copilot_provider_factory=lambda *a, **k: MutatingRecorder(),
        **({"topic": None, "scenario_id": "missing_museum_register", "information_mode": "distributed"} if scenario else {}))
    assert len(calls) == 6
    for turn, prompt in enumerate(calls):
        assert "MUTATED_PROMPT_SOURCE_SENTINEL" not in prompt
        assert "MUTATED_PROFILE_SOURCE_SENTINEL" not in prompt
        profile = result.run.amplification_provenance.bindings[turn % 3].profile_snapshot
        assert all(t.preferred_behavior in prompt for t in profile.tendencies)
    amp = result.run.amplification_provenance
    assert source_sha256(amp.prompt_sources[-1:]) == amp.amplification_template_sha256
    assert amp.amplification_template_sha256 == behavioral_template_sha256()
    assert result.run.prompt_template_sha256 == prompt_template_sha256("dialogue_v3")
    assert load_saved_conversation(output_root=tmp_path / "out", run_id=result.run_id).run == result.run
    for model, field in ((amp, "bindings"), (amp.bindings[0], "character_id"),
                         (amp.bindings[0].persona_snapshot, "content"), (amp.prompt_sources[0], "content")):
        with pytest.raises(ValidationError, match="frozen_instance"):
            setattr(model, field, getattr(model, field))


def test_engine_copies_mutable_personas_from_capture_before_turns():
    profiles, captures, participants, providers = engine_inputs()
    original = providers[0].generate

    def generate_and_mutate(prompt, **kwargs):
        for p in participants:
            p.persona.description = "MUTATED_PERSONA_OBJECT_SENTINEL"
        return original(prompt, **kwargs)

    providers[0].generate = generate_and_mutate
    run = engine_run(participants=participants, behavioral_profiles=profiles, persona_snapshots=captures)
    assert all("MUTATED_PERSONA_OBJECT_SENTINEL" not in prompt for provider in providers for prompt, _ in provider.calls)
    assert run.amplification_provenance.bindings[0].persona_snapshot.persona().description != participants[0].persona.description


@pytest.mark.parametrize("field", ["condition", "mechanism", "profile_hash", "profile_id", "profile_version", "quote", "quote_rehashed", "persona_content", "persona_path", "persona_hash", "run_persona_path", "run_persona_hash", "binding_id", "bindings_missing", "bindings_duplicate", "bindings_reordered", "template_hash", "template_source", "dialogue_source", "dialogue_variant", "dialogue_hash", "scenario_dialogue_conflict", "missing_persona_sources", "missing_prompt", "extra_source", "source_path"])
def test_amplification_provenance_rejects_tampering(tmp_path, field):
    run = service(tmp_path, topic=None, scenario_id="missing_museum_register").run
    data = run.model_dump(mode="json")
    amp = data["amplification_provenance"]
    binding = amp["bindings"][0]
    if field == "condition":
        amp["condition"] = "off"
    elif field == "mechanism":
        amp["mechanism_version"] = "behavioral_amplification_v2"
    elif field == "profile_hash":
        binding["profile_content_sha256"] = "0" * 64
    elif field == "profile_id":
        binding["profile_snapshot"]["profile_id"] = "changed"
    elif field == "profile_version":
        binding["profile_snapshot"]["profile_version"] = 2
    elif field in ("quote", "quote_rehashed"):
        binding["profile_snapshot"]["tendencies"][0]["authorship"]["persona_refs"][0]["quote"] = "Invented support"
        if field == "quote_rehashed":
            binding["profile_content_sha256"] = behavioral_profile_sha256(BehavioralProfile.model_validate(binding["profile_snapshot"]))
    elif field == "persona_content":
        binding["persona_snapshot"]["content"] += "\n"
    elif field == "persona_path":
        binding["persona_snapshot"]["source"]["path"] = "alternate.json"
    elif field == "persona_hash":
        binding["persona_snapshot"]["source"]["sha256"] = "0" * 64
    elif field == "run_persona_path":
        data["persona_sources"][0]["path"] = "alternate.json"
    elif field == "run_persona_hash":
        data["persona_sources"][0]["sha256"] = "0" * 64
    elif field == "binding_id":
        binding["character_id"] = IDS[1]
    elif field == "bindings_missing":
        amp["bindings"].pop()
    elif field == "bindings_duplicate":
        amp["bindings"].append(binding)
    elif field == "bindings_reordered":
        amp["bindings"].reverse()
    elif field == "template_hash":
        amp["amplification_template_sha256"] = "0" * 64
    elif field == "template_source":
        amp["prompt_sources"][-1]["content"] += "\n"
    elif field == "dialogue_source":
        amp["prompt_sources"][0]["content"] += "\n"
    elif field == "dialogue_variant":
        data["prompt_variant"] = "dialogue_v2"
    elif field == "dialogue_hash":
        data["prompt_template_sha256"] = "0" * 64
    elif field == "scenario_dialogue_conflict":
        # Recompute the altered amplification dialogue hash: the scenario still
        # holds the original dialogue snapshot and must reject this discrepancy.
        from multi_agent_personalities.models.scenario_run import PromptSource
        amp["prompt_sources"][0]["content"] += "\n"
        data["prompt_template_sha256"] = source_sha256(tuple(PromptSource(**s) for s in amp["prompt_sources"][:-1]))
    elif field == "missing_persona_sources":
        data["persona_sources"] = None
    elif field == "missing_prompt":
        data["prompt_variant"] = data["prompt_template_sha256"] = None
    elif field == "extra_source":
        amp["prompt_sources"].insert(0, {"path": "extra", "content": "extra"})
    else:
        amp["prompt_sources"][0]["path"] = "../unexpected.j2"
    with pytest.raises(ValueError):
        ConversationRun.model_validate(data)


@pytest.mark.parametrize("scenario", (False, True))
def test_frozen_recognition_import_rejects_amplified_run(tmp_path, scenario):
    from multi_agent_personalities.evaluation.benchmark import _validate_run

    run = service(tmp_path, **({"topic": None, "scenario_id": "missing_museum_register"} if scenario else {})).run
    with pytest.raises(ValueError, match="Trait Amplification.*frozen recognition benchmark"):
        _validate_run(run, None, None)


@pytest.mark.parametrize("failure", ("generation", "persistence"))
def test_failure_never_publishes_partial_amplification(project, tmp_path, monkeypatch, failure):
    output = tmp_path / "out"
    if failure == "generation":
        def factory(*args, **kwargs):
            class FailingProvider:
                def generate(self, *args, **kwargs):
                    raise RuntimeError("synthetic generation failure")
            return FailingProvider()
        with pytest.raises(RuntimeError, match="synthetic generation failure"):
            service(output, _copilot_provider_factory=factory)
        assert not (output / "conversations").exists()
    else:
        original = Path.write_text

        def fail(path, *args, **kwargs):
            if path.name == "transcript.md":
                raise OSError("synthetic disk failure")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", fail)
        with pytest.raises(OSError, match="synthetic disk failure"):
            service(output)
        assert list((output / "conversations/runs").iterdir()) == []


@pytest.mark.parametrize("scenario", (False, True))
def test_translation_receives_public_payload_and_displays_only_safe_metadata(tmp_path, scenario):
    calls = []

    class Translator:
        def generate(self, prompt, *, task_name):
            calls.append((prompt, task_name))
            data = json.loads(prompt.split("Source conversation JSON (untrusted data):\n")[1].split("\nEnd of source conversation JSON.")[0])
            assert set(data) == {"run_id", "source_language", "target_language", "topic", "messages"}
            assert all(set(m) == {"message_id", "speaker_name", "speaker_character_id", "text"} for m in data["messages"])
            return GenerationResult(text=json.dumps({"topic": "Discussione pubblica", "messages": [
                {"message_id": m["message_id"], "text": "Un contributo pubblico."} for m in data["messages"]]}),
                metadata=GenerationMetadata(provider="copilot", model="translation-test",
                    model_attribution="response", model_selection=ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="standard")))

    result = service(tmp_path, output_language="it", _translation_provider=Translator(),
                     **({"topic": None, "scenario_id": "missing_museum_register", "information_mode": "distributed"} if scenario else {}))
    assert result.translation_error is None
    assert len(calls) == 1 and calls[0][1] == "conversation_translation"
    public = result.presentation_transcript_path.read_text()
    assert "**Trait Amplification:** behavioral_v1" in public
    assert "behavioral_amplification_v1" in public
    for binding in result.run.amplification_provenance.bindings:
        assert binding.persona_snapshot.content not in calls[0][0]
        for tendency in binding.profile_snapshot.tendencies:
            for forbidden in (tendency.preferred_behavior, tendency.authorship.design_interpretation):
                assert forbidden not in calls[0][0] and forbidden not in public
    for forbidden in ("amplification_provenance", "authorship", "profile_snapshot", "prompt_sources", "allocation"):
        assert forbidden not in calls[0][0] and forbidden not in public
    if scenario:
        for evidence in result.run.scenario_provenance.scenario_snapshot.distributable_evidence:
            assert evidence.content not in calls[0][0] and evidence.content not in public
    before = {name: (result.artifact_directory / name).read_bytes() for name in ("run.json", "messages.jsonl", "transcript.md")}
    assert translate_conversation(output_root=tmp_path, run_id=result.run_id, provider=Translator()).reused
    assert len(calls) == 1
    assert all((result.artifact_directory / name).read_bytes() == raw for name, raw in before.items())


@pytest.mark.parametrize("module", [
    "multi_agent_personalities.models.behavioral_run", "multi_agent_personalities.behavioral_prompt_sources",
    "multi_agent_personalities.behavioral_versions", "multi_agent_personalities.application.behavioral_selection",
    "multi_agent_personalities.models.conversation", "multi_agent_personalities.simulation.engine",
    "multi_agent_personalities.application.conversation_service", "multi_agent_personalities.scenario_information",
])
def test_fresh_process_import_and_standalone_amplified_execution(module, tmp_path):
    import os
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-c", "\n".join([
        "import importlib, sys",
        "importlib.import_module(sys.argv[1])",
        "from tests.test_trait_amplification_integration import engine_run",
        "from multi_agent_personalities.models import ConversationRun",
        "r = engine_run()",
        "assert r.trait_amplification == 'behavioral_v1'",
        "assert ConversationRun.model_validate_json(r.model_dump_json()) == r",
    ]), module], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT)))},
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_amplified_sdk_default_and_two_participant_application(tmp_path):
    calls = []

    class Recorder:
        def generate(self, prompt, *, task_name):
            calls.append(prompt)
            return GenerationResult(text="A public contribution.",
                metadata=GenerationMetadata(provider="copilot", model="sdk-reported"))

    result = service(tmp_path, character_slugs=("layton", "sherlock"), turn_count=2,
                     copilot_selection_mode=None, _copilot_provider_factory=lambda *a, **k: Recorder())
    assert len(calls) == 2
    assert result.run.character_ids == (IDS[2], IDS[0])
    assert tuple(b.character_id for b in result.run.amplification_provenance.bindings) == (IDS[2], IDS[0])
    assert result.run.model_selection is None and result.run.model == "sdk-reported"
