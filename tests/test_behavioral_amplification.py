"""Final-provider-input contracts for optional behavioral amplification."""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from multi_agent_personalities.agent_runtime import generate_reply
from multi_agent_personalities.behavioral_profiles import PROJECT_ROOT, load_behavioral_profiles
from multi_agent_personalities.models.persona import Persona
from multi_agent_personalities.models.scenario import Scenario
from multi_agent_personalities.scenario_information import cyclic_allocation, project_information
from tests.test_agent_runtime import SpyProvider, FIXED_TIME, make_message

VARIANTS = ("baseline_v1", "dialogue_v2", "dialogue_v3")
MODES = ("traditional", "shared", "distributed")
IDS = ("sherlock_holmes", "hercule_poirot", "professor_layton")
GOLDEN = Path(__file__).parent / "fixtures" / "pre_amplification_prompt_hashes.json"


def synthetic_scenario():
    return Scenario(
        scenario_id="amplification_isolation", version=1, title="Synthetic test",
        public_background="PUBLIC_BACKGROUND_SENTINEL", objective="PUBLIC_OBJECTIVE_SENTINEL",
        hypotheses=(
            {"hypothesis_id": "h1", "explanation": "PUBLIC_CANDIDATE_ONE"},
            {"hypothesis_id": "h2", "explanation": "PUBLIC_CANDIDATE_TWO"},
        ),
        public_evidence=({"evidence_id": "public", "content": "PUBLIC_EVIDENCE_SENTINEL"},),
        distributable_evidence=tuple(
            {"evidence_id": f"package_{i}", "content": f"PRIVATE_EVIDENCE_{i}_SENTINEL",
             "source": f"PRIVATE_SOURCE_{i}_SENTINEL"} for i in range(3)
        ),
    )


def inputs(character, mode, count, rotation=0):
    profile = next(p for p in load_behavioral_profiles() if p.character_id == character)
    persona = Persona.model_validate_json((PROJECT_ROOT / profile.source_persona.path).read_bytes())
    history = [make_message(turn_index=i, speaker_name=IDS[i],
                            text=f"HISTORY_{i}_SENTINEL " + "{topic} {{ 7 * 7 }}\nLine two.")
               for i in range(count)]
    context = None
    if mode != "traditional":
        scenario = synthetic_scenario()
        context = project_information(scenario, cyclic_allocation(scenario, IDS, rotation=rotation),
                                      participant_id=character, information_mode=mode)
    return persona, profile, history, context


def call(provider, *, character=IDS[0], mode="traditional", count=0,
         variant="baseline_v1", rotation=0, delegated=False, **overrides):
    persona, profile, history, context = inputs(character, mode, count, rotation)
    arguments = dict(persona=persona, history=history, topic="FIXED_TOPIC_SENTINEL",
                     run_id="run_001", turn_index=count, provider=provider,
                     provider_name="mock", timestamp=FIXED_TIME,
                     prompt_variant=variant, scenario_context=context)
    arguments.update(overrides)
    if delegated:
        from multi_agent_personalities.simulation.participant import (
            ConversationParticipant, generate_participant_reply,
        )
        participant = ConversationParticipant(**{key: arguments.pop(key) for key in (
            "persona", "provider", "provider_name")},
            model_name=arguments.pop("model_name", None),
            model_selection=arguments.pop("model_selection", None))
        return generate_participant_reply(participant=participant, **arguments)
    return generate_reply(**arguments)


@pytest.mark.parametrize("character", IDS)
@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("count", (0, 2))
def test_disabled_matches_prechange_final_prompt(character, variant, mode, count):
    golden = json.loads(GOLDEN.read_text())
    provider = SpyProvider()
    call(provider, character=character, variant=variant, mode=mode, count=count)
    key = f"{character}/{variant}/{mode}/{count}"
    assert sha256(provider.calls[0][0].encode()).hexdigest() == golden["sha256"][key]
    assert len(provider.calls) == 1


def changed_profile(profile, change):
    from multi_agent_personalities.models.behavioral_profile import BehavioralProfile

    data = profile.model_dump(mode="json")
    change(data)
    return BehavioralProfile.model_validate(data)


@pytest.mark.parametrize("character", IDS)
@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("delegated", (False, True))
def test_authored_profiles_final_prompts_and_complete_history(character, variant, mode, delegated):
    from multi_agent_personalities.agent_runtime.behavioral_amplification import render_behavioral_amplification

    persona, profile, history, context = inputs(character, mode, 2)
    before = (profile.model_dump_json(), [m.model_dump_json() for m in history],
              None if context is None else context.model_dump_json())
    plain, amplified = SpyProvider(), SpyProvider()
    call(plain, character=character, variant=variant, mode=mode, count=2, delegated=delegated)
    message = call(amplified, character=character, variant=variant, mode=mode, count=2,
                   delegated=delegated, behavioral_profile=profile, history=history,
                   scenario_context=context)
    assert len(plain.calls) == len(amplified.calls) == 1
    extension = render_behavioral_amplification(profile, character_id=character)
    prompt = amplified.calls[0][0]
    assert prompt == plain.calls[0][0] + "\n" + extension
    assert message == message.model_validate(message.model_dump())
    assert message.message_id == "run_001_message_0002"
    assert message.speaker_character_id == character
    assert message.timestamp == FIXED_TIME
    assert message.generation_metadata is amplified.result.metadata
    positions = []
    for tendency in profile.tendencies:
        fields = (tendency.activation_condition, tendency.attention_priority,
                  tendency.preferred_behavior, tendency.boundaries)
        for value in fields:
            assert extension.count(value) == 1
        positions.extend(extension.index(value) for value in fields)
        assert tendency.tendency_id not in extension
        assert tendency.authorship.design_interpretation not in extension
    assert positions == sorted(positions)
    assert profile.profile_id not in extension
    assert profile.character_id not in extension
    assert profile.source_persona.path not in extension
    assert profile.source_persona.sha256 not in extension
    for other in load_behavioral_profiles():
        if other.character_id != character:
            for tendency in other.tendencies:
                assert tendency.preferred_behavior not in prompt
    for i, old in enumerate(history):
        assert prompt.count(old.text) == 1
        assert f"[Turn {i}] {old.speaker_name}: {old.text}" in prompt
    assert prompt.index(history[0].text) < prompt.index(history[1].text)
    assert before == (profile.model_dump_json(), [m.model_dump_json() for m in history],
                      None if context is None else context.model_dump_json())


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("delegated", (False, True))
def test_explicit_none_preserves_bytes_without_reading_amplification_source(variant, mode, delegated, tmp_path):
    import shutil
    from multi_agent_personalities.behavioral_prompt_sources import (
        PROMPT_DIRECTORY, AMPLIFICATION_TEMPLATES, BEHAVIORAL_AMPLIFICATION_VERSION,
    )

    shutil.copytree(PROMPT_DIRECTORY, tmp_path / "prompts")
    directory = tmp_path / "prompts"
    (directory / AMPLIFICATION_TEMPLATES[BEHAVIORAL_AMPLIFICATION_VERSION]).unlink()
    plain, explicit = SpyProvider(), SpyProvider()
    call(plain, variant=variant, mode=mode, count=2)
    call(explicit, variant=variant, mode=mode, count=2, delegated=delegated,
         behavioral_profile=None, _prompt_directory=directory)
    assert explicit.calls == plain.calls


@pytest.mark.parametrize("wrong", [False, True, 0, "sherlock_holmes", {}, [], object()])
@pytest.mark.parametrize("delegated", (False, True))
def test_invalid_types_fail_before_generation(wrong, delegated):
    provider = SpyProvider()
    with pytest.raises(ValueError, match="must be a BehavioralProfile"):
        call(provider, behavioral_profile=wrong, delegated=delegated)
    assert provider.calls == []


@pytest.mark.parametrize("delegated", (False, True))
def test_identity_mismatch_fails_before_generation(delegated):
    provider = SpyProvider()
    wrong = load_behavioral_profiles()[1]
    with pytest.raises(ValueError, match="must match the generating character"):
        call(provider, behavioral_profile=wrong, delegated=delegated)
    assert not provider.calls


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", ("shared", "distributed"))
@pytest.mark.parametrize("rotation", range(3))
@pytest.mark.parametrize("character", IDS)
def test_private_information_and_sources_remain_isolated(variant, mode, rotation, character):
    profile = inputs(character, mode, 0)[1]
    provider = SpyProvider()
    call(provider, character=character, mode=mode, variant=variant,
         rotation=rotation, behavioral_profile=profile)
    assert len(provider.calls) == 1
    prompt = provider.calls[0][0]
    owned = (IDS.index(character) + rotation) % 3
    for i in range(3):
        expected = mode == "shared" or i == owned
        assert (f"PRIVATE_EVIDENCE_{i}_SENTINEL" in prompt) == expected
        assert (f"PRIVATE_SOURCE_{i}_SENTINEL" in prompt) == expected
    assert "PUBLIC_EVIDENCE_SENTINEL" in prompt
    assert "correct_explanation" not in prompt
    assert "ground_truth" not in prompt


def sentinel_profile(character):
    base = next(p for p in load_behavioral_profiles() if p.character_id == character)

    def replace(data):
        data["profile_id"] = "operator_profile_id_sentinel"
        data["source_persona"] = {"path": "operator_source_path_sentinel.json", "sha256": "0" * 64}
        for i, tendency in enumerate(data["tendencies"]):
            tendency["tendency_id"] = f"internal_tendency_sentinel_{i}"
            tendency["dimensions"] = ["ethical"]
            for field in ("activation_condition", "attention_priority", "preferred_behavior", "boundaries"):
                tendency[field] = f"{character}_{i}_{field}_SENTINEL {{topic}} {{{{ 7 * 7 }}}}" + " {% invalid %}"
            tendency["authorship"]["design_interpretation"] = "OPERATOR_DESIGN_SENTINEL"
            for ref in tendency["authorship"]["persona_refs"]:
                ref["quote"] = "OPERATOR_QUOTE_SENTINEL"
    return changed_profile(base, replace)


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", MODES)
def test_allowlist_and_literal_profile_data(variant, mode, monkeypatch):
    profile = sentinel_profile(IDS[0])
    provider = SpyProvider()

    def forbidden(*args, **kwargs):
        raise AssertionError("runtime must not load profiles or Personas")

    # Inputs have already been loaded by the caller; guard runtime reads only.
    persona, _, history, context = inputs(IDS[0], mode, 2)
    original = Path.read_text

    def read_prompt_only(path, *args, **kwargs):
        assert "prompts" in path.parts
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(Path, "read_text", read_prompt_only)
    generate_reply(persona=persona, history=history, topic="FIXED_TOPIC_SENTINEL",
                   run_id="run_001", turn_index=2, provider=provider, provider_name="mock",
                   timestamp=FIXED_TIME, prompt_variant=variant, scenario_context=context,
                   behavioral_profile=profile)
    prompt = provider.calls[0][0]
    for forbidden_value in ("operator_profile_id_sentinel", "operator_source_path_sentinel",
                            "0" * 64, "internal_tendency_sentinel", "OPERATOR_DESIGN_SENTINEL",
                            "OPERATOR_QUOTE_SENTINEL", "authorship", "persona_refs", "dimensions"):
        assert forbidden_value not in prompt
    for tendency in profile.tendencies:
        assert tendency.preferred_behavior in prompt
    assert "{{ 7 * 7 }}" in prompt
    assert "{% invalid %}" in prompt
    assert len(provider.calls) == 1


def test_renderer_context_has_only_operational_fields(tmp_path):
    from multi_agent_personalities.agent_runtime.behavioral_amplification import render_behavioral_amplification

    directory = tmp_path / "conversation"
    directory.mkdir()
    (directory / "behavioral_amplification_v1.j2").write_text(
        "{{ tendencies[0].keys()|list }}")
    rendered = render_behavioral_amplification(sentinel_profile(IDS[0]), character_id=IDS[0],
                                              template_directory=tmp_path)
    assert rendered == "['activation_condition', 'attention_priority', 'preferred_behavior', 'boundaries']\n"


def test_template_source_snapshots_control_the_actual_final_prompt(tmp_path, monkeypatch):
    import shutil
    from multi_agent_personalities.agent_runtime import runtime
    from multi_agent_personalities.behavioral_prompt_sources import PROMPT_DIRECTORY

    directory = tmp_path / "snapshot"
    shutil.copytree(PROMPT_DIRECTORY, directory)
    profile = sentinel_profile(IDS[0])
    source = directory / "conversation/behavioral_amplification_v1.j2"
    source.write_text("CAPTURED_SOURCE_SENTINEL\n{{ tendencies[0].preferred_behavior }}\n")
    # No repository-source fallback for any part of the composed prompt.
    monkeypatch.setattr(runtime, "_PROMPT_DIRECTORY", tmp_path / "missing")
    for variant in VARIANTS:
        for mode in MODES:
            provider = SpyProvider()
            call(provider, variant=variant, mode=mode, behavioral_profile=profile,
                 _prompt_directory=directory, delegated=True)
            assert provider.calls[0][0].endswith(
                "\nCAPTURED_SOURCE_SENTINEL\n" + profile.tendencies[0].preferred_behavior + "\n")
            assert "## Behavioral priorities" not in provider.calls[0][0]
    source.unlink()
    provider = SpyProvider()
    with pytest.raises(FileNotFoundError):
        call(provider, behavioral_profile=profile, _prompt_directory=directory)
    assert not provider.calls


@pytest.mark.parametrize("selection_mode", ("fixed", "fusion", "fusion_missing", "fusion_ambiguous"))
@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("mode", MODES)
def test_fixed_and_fusion_metadata_preserved(selection_mode, variant, mode):
    from multi_agent_personalities.models import GenerationMetadata, ModelSelection, TokenUsage

    fusion = selection_mode.startswith("fusion")
    selection = ModelSelection(mode="fusion" if fusion else "fixed",
                               requested_model="fusion" if fusion else "fixed-test-model")
    unknown = selection_mode in ("fusion_missing", "fusion_ambiguous")
    attribution = selection_mode.split("_")[-1] if unknown else "response"
    metadata = GenerationMetadata(provider="copilot", model=None if unknown else "fixed-test-model",
                                  model_selection=selection, model_attribution=attribution,
                                  usage=TokenUsage(input_tokens=42, output_tokens=7),
                                  finish_reason="stop", retry_count=0, request_id="request-sentinel")
    provider = SpyProvider(metadata=metadata)
    message = call(provider, variant=variant, mode=mode, delegated=True,
                   behavioral_profile=inputs(IDS[0], mode, 0)[1],
                   provider_name="copilot", model_selection=selection,
                   model_name=None if fusion else "fixed-test-model")
    assert message.generation_metadata is metadata
    assert message.model == metadata.model
    assert message.text == provider.result.text
    assert len(provider.calls) == 1


def test_real_mock_generation_remains_deterministic(tmp_path):
    from tests.test_conversation_participant import CountingMockProvider, response_file

    provider = CountingMockProvider(response_file(tmp_path))
    plain = call(provider)
    amplified = call(provider, behavioral_profile=inputs(IDS[0], "traditional", 0)[1])
    assert plain == amplified
    assert provider.calls == 2


def test_fingerprints_are_canonical_independent_and_reproducible(tmp_path):
    import shutil
    import yaml
    from multi_agent_personalities.agent_runtime.behavioral_amplification import render_behavioral_amplification
    from multi_agent_personalities.behavioral_prompt_sources import (
        AMPLIFICATION_TEMPLATES, BEHAVIORAL_AMPLIFICATION_VERSION, PROMPT_DIRECTORY,
        behavioral_profile_sha256, behavioral_template_sha256,
    )
    from multi_agent_personalities.models.behavioral_profile import BehavioralProfile
    from multi_agent_personalities.prompt_variants import prompt_template_sha256
    from multi_agent_personalities.scenario_prompt_sources import scenario_context_sha256

    directory = tmp_path / "snapshot"
    shutil.copytree(PROMPT_DIRECTORY, directory)
    profile = sentinel_profile(IDS[0])
    canonical = json.dumps(profile.model_dump(mode="json"), sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False).encode()
    content_hash = behavioral_profile_sha256(profile)
    assert content_hash == sha256(canonical).hexdigest()
    assert content_hash == behavioral_profile_sha256(BehavioralProfile.model_validate_json(profile.model_dump_json()))
    # YAML key order and layout are not validated-content changes.
    raw_yaml = yaml.safe_dump(profile.model_dump(mode="json"), sort_keys=False)
    reconstructed = BehavioralProfile.model_validate(yaml.safe_load("# layout only\n" + raw_yaml))
    assert behavioral_profile_sha256(reconstructed) == content_hash
    name = AMPLIFICATION_TEMPLATES[BEHAVIORAL_AMPLIFICATION_VERSION]
    digest = sha256()
    for value in (name.encode(), (directory / name).read_bytes()):
        digest.update(len(value).to_bytes(8, "big") + value)
    template_hash = behavioral_template_sha256()
    assert template_hash == digest.hexdigest() == behavioral_template_sha256(template_directory=directory)
    original_dialogue = {v: prompt_template_sha256(v, directory) for v in VARIANTS}
    original_scenario = scenario_context_sha256(template_directory=directory)
    (directory / name).write_bytes((directory / name).read_bytes() + b"\n")
    assert behavioral_template_sha256(template_directory=directory) != template_hash
    assert behavioral_profile_sha256(profile) == content_hash
    assert {v: prompt_template_sha256(v, directory) for v in VARIANTS} == original_dialogue
    assert scenario_context_sha256(template_directory=directory) == original_scenario
    # Conversely, other prompt families do not enter the amplification hash.
    (directory / name).write_bytes((PROMPT_DIRECTORY / name).read_bytes())
    for other in ("agent_system_prompt.j2", "conversation/dialogue_policy_v3.md",
                  "conversation/scenario_context_v1.j2"):
        (directory / other).write_text("CHANGED_UNRELATED_SOURCE")
        assert behavioral_template_sha256(template_directory=directory) == template_hash
    changed = changed_profile(profile, lambda d: d["tendencies"][0].update(preferred_behavior="Reconsider café evidence."))
    assert behavioral_profile_sha256(changed) != content_hash
    assert behavioral_template_sha256() == template_hash
    reordered = changed_profile(profile, lambda d: d["tendencies"].reverse())
    assert behavioral_profile_sha256(reordered) != content_hash
    metadata_only = changed_profile(profile, lambda d: d["tendencies"][0]["authorship"].update(
        design_interpretation="Changed operator note."))
    assert behavioral_profile_sha256(metadata_only) != content_hash
    assert render_behavioral_amplification(metadata_only, character_id=IDS[0]) == render_behavioral_amplification(profile, character_id=IDS[0])


@pytest.mark.parametrize("version", ["unknown", None, [], 1])
def test_template_fingerprint_rejects_unknown_versions(version):
    from multi_agent_personalities.behavioral_prompt_sources import behavioral_template_sha256

    with pytest.raises(ValueError, match="unsupported behavioral amplification version"):
        behavioral_template_sha256(version=version)


@pytest.mark.parametrize("wrong", [None, {}, "profile"])
def test_content_fingerprint_requires_typed_profile(wrong):
    from multi_agent_personalities.behavioral_prompt_sources import behavioral_profile_sha256

    with pytest.raises(ValueError, match="must be a BehavioralProfile"):
        behavioral_profile_sha256(wrong)


def test_template_preserves_conditional_semantics_and_safeguards():
    from multi_agent_personalities.agent_runtime.behavioral_amplification import render_behavioral_amplification

    text = render_behavioral_amplification(load_behavioral_profiles()[0], character_id=IDS[0])
    for phrase in ("selectively when relevant", "none must activate in every turn",
                   "maintaining independent judgment", "original evidence discipline authoritative",
                   "Agreement is valid when justified", "Do not force disagreement, questions",
                   "exclusive investigative roles or predetermined conclusions",
                   "Do not invent evidence, observations, mistakes or previous opinions",
                   "unsupported psychological interpretations", "exaggerated stereotypes",
                   "increased catchphrase frequency", "instead of repeating summaries",
                   "Do not report which preferences you applied"):
        assert phrase in text


@pytest.mark.parametrize("module", [
    "multi_agent_personalities.behavioral_prompt_sources",
    "multi_agent_personalities.agent_runtime.behavioral_amplification",
    "multi_agent_personalities.agent_runtime.runtime",
    "multi_agent_personalities.simulation.participant",
    "multi_agent_personalities.models.behavioral_profile",
    "multi_agent_personalities.scenario_information",
])
def test_fresh_process_imports_and_runtime(module, tmp_path):
    import os
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-c", "\n".join([
        "import importlib, sys",
        "importlib.import_module(sys.argv[1])",
        "from multi_agent_personalities.behavioral_profiles import load_behavioral_profiles",
        "from multi_agent_personalities.behavioral_prompt_sources import behavioral_template_sha256, behavioral_profile_sha256",
        "from tests.test_behavioral_amplification import call, SpyProvider",
        "p = load_behavioral_profiles()[0]",
        "assert len(behavioral_template_sha256()) == len(behavioral_profile_sha256(p)) == 64",
        "provider = SpyProvider()",
        "call(provider, behavioral_profile=p, delegated=True, mode='distributed')",
        "assert len(provider.calls) == 1",
        "assert '## Behavioral priorities' in provider.calls[0][0]",
    ]), module], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join((str(PROJECT_ROOT / "src"), str(PROJECT_ROOT)))},
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
