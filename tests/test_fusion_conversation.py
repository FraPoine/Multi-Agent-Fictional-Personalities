"""Offline routing, provenance, persistence, and policy-boundary coverage."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from multi_agent_personalities.application import run_conversation
from multi_agent_personalities.application.conversation_service import _load_personas
from multi_agent_personalities.models import ConversationRun, GenerationMetadata, GenerationResult, Message
from multi_agent_personalities.models.model_selection import ModelSelection, resolve_model_selection
from multi_agent_personalities.simulation import ConversationParticipant, RoundRobinSelector, simulate_chat


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
FUSION = ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="standard")
MODELS = ("gpt-6-luna", "mai-code-2-flash", "gpt-6-luna", None)


def offline_factory(models=MODELS, *, selection=FUSION):
    calls = []
    constructions = []

    class Provider:
        def generate(self, prompt, *, task_name):
            turn = len(calls)
            calls.append((prompt, task_name))
            model = models[turn]
            return GenerationResult(
                text=f"Contribution {turn}.",
                metadata=GenerationMetadata(
                    provider="copilot", model=model, model_selection=selection,
                    model_attribution="response" if model else "ambiguous",
                ),
            )

    def factory(model, **kwargs):
        constructions.append((model, kwargs))
        return Provider()

    return factory, calls, constructions


def run_fusion(tmp_path, *, factory=None, **overrides):
    options = dict(
        character_slugs=["sherlock", "poirot", "layton"],
        topic="How should conflicting testimony be weighed?", turn_count=4,
        provider="copilot", copilot_selection_mode="fusion", prompt_variant="dialogue_v3",
        project_root=ROOT, output_root=tmp_path, timestamp=NOW, run_id="fusion_test",
        _copilot_provider_factory=factory or offline_factory()[0],
    )
    options.update(overrides)
    return run_conversation(**options)


def test_fusion_mixed_and_unknown_models_preserve_order_and_artifacts(tmp_path):
    factory, calls, constructions = offline_factory()
    result = run_fusion(tmp_path, factory=factory)
    run = result.run
    assert constructions == [("fusion", {"selection_mode": "fusion", "fusion_tier": "standard"})] * 3
    assert run.model_selection == FUSION
    assert run.configured_model == "fusion"
    assert run.model is None
    assert run.observed_models == ("gpt-6-luna", "mai-code-2-flash")
    assert run.unattributed_turn_count == 1
    assert tuple(message.model for message in run.messages) == MODELS
    assert [message.speaker_character_id for message in run.messages] == [
        "sherlock_holmes", "hercule_poirot", "professor_layton", "sherlock_holmes",
    ]
    assert run.prompt_variant == "dialogue_v3"
    assert len(run.persona_sources) == 3
    for turn, (prompt, task) in enumerate(calls):
        assert task == "agent_reply"
        for earlier in run.messages[:turn]:
            assert earlier.text in prompt
    assert ConversationRun.model_validate_json((result.artifact_directory / "run.json").read_text()) == run
    assert [Message.model_validate_json(line) for line in
            (result.artifact_directory / "messages.jsonl").read_text().splitlines()] == list(run.messages)
    transcript = result.transcript_path.read_text()
    assert "**Selection mode:** fusion" in transcript
    assert "**Fusion tier:** standard" in transcript
    assert "**Reported response models:** gpt-6-luna, mai-code-2-flash" in transcript
    assert "**Unattributed turns:** 1" in transcript
    assert "**Reported response model:** unknown (ambiguous)" in transcript


@pytest.mark.parametrize("models,expected,unknown", [
    (("a", "a", "a", "a"), "a", 0),
    (("a", "b", "a", "b"), None, 0),
    ((None, None, None, None), None, 4),
    (("a", None, "a", "a"), None, 1),
])
def test_fusion_run_summary_requires_complete_uniform_attribution(tmp_path, models, expected, unknown):
    run = run_fusion(tmp_path, factory=offline_factory(models)[0]).run
    assert run.model == expected
    assert run.unattributed_turn_count == unknown


@pytest.mark.parametrize("overrides", [
    {"copilot_model": "fixed-model"},
    {"copilot_fusion_tier": "invalid"},
    {"copilot_selection_mode": "invalid"},
    {"provider": "mock"},
    {"copilot_selection_mode": "fixed"},
])
def test_invalid_service_policy_fails_before_provider_or_persistence(tmp_path, overrides):
    factory, calls, constructions = offline_factory()
    with pytest.raises(ValueError):
        run_fusion(tmp_path, factory=factory, **overrides)
    assert not calls and not constructions
    assert not (tmp_path / "conversations").exists()


def test_generation_policy_must_match_requested_fusion_tier(tmp_path):
    other = ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="high")
    factory, calls, _ = offline_factory(selection=other)
    with pytest.raises(ValueError, match="selection policy"):
        run_fusion(tmp_path, factory=factory)
    assert len(calls) == 1
    assert not (tmp_path / "conversations").exists()


def test_participants_cannot_mix_selection_policies():
    personas = _load_personas(["sherlock", "poirot"], ROOT)
    factory, calls, _ = offline_factory()
    participants = [
        ConversationParticipant(persona=personas[0], provider=factory(None), provider_name="copilot", model_selection=FUSION),
        ConversationParticipant(persona=personas[1], provider=factory(None), provider_name="copilot"),
    ]
    with pytest.raises(ValueError, match="uniform model selection"):
        simulate_chat(participants=participants, speaker_selector=RoundRobinSelector(), topic="T", turn_count=2, seed=42)
    assert not calls


@pytest.mark.parametrize("change", ["summary", "unknown_count", "model", "request", "message_policy", "message_model"])
def test_run_rejects_inconsistent_fusion_provenance(tmp_path, change):
    payload = run_fusion(tmp_path).run.model_dump(mode="json")
    if change == "summary":
        payload["observed_models"] = ["invented"]
    elif change == "unknown_count":
        payload["unattributed_turn_count"] = 0
    elif change == "model":
        payload["model"] = "gpt-6-luna"
    elif change == "request":
        payload["configured_model"] = "gpt-6-luna"
    elif change == "message_policy":
        payload["messages"][0]["generation_metadata"]["model_selection"]["fusion_tier"] = "high"
    else:
        payload["messages"][-1]["model"] = "fusion"
    with pytest.raises(ValueError):
        ConversationRun.model_validate(payload)


def test_historical_artifacts_do_not_gain_unrecorded_provenance(tmp_path):
    # Construct legacy-shaped records, including the configured-model fallback.
    message = dict(message_id="old_0", run_id="old", turn_index=0,
                   speaker_character_id="sherlock_holmes", speaker_name="Sherlock Holmes",
                   text="Historical response", provider="copilot", model="configured",
                   timestamp=NOW.isoformat(), generation_metadata={"provider": "copilot"})
    payload = dict(run_id="old", topic="T", character_ids=["sherlock_holmes", "hercule_poirot"],
                   turn_count=1, seed=42, provider="copilot", model="configured",
                   configured_model="configured", created_at=NOW.isoformat(), status="completed", messages=[message])
    path = tmp_path / "historical.json"
    raw = json.dumps(payload)
    path.write_text(raw)
    run = ConversationRun.model_validate_json(path.read_text())
    assert run.model_selection is None
    assert run.observed_models is None and run.unattributed_turn_count is None
    assert run.messages[0].generation_metadata.model_attribution is None
    assert run.messages[0].generation_metadata.model_selection is None
    assert path.read_text() == raw


def test_validated_policy_defaults_and_fixed_semantics():
    assert resolve_model_selection(None) is None
    fixed = resolve_model_selection("m", selection_mode="fixed")
    assert fixed == ModelSelection(mode="fixed", requested_model="m")
    assert resolve_model_selection(None, selection_mode="fusion") == FUSION
    assert ModelSelection(mode="fusion", requested_model="fusion") == FUSION
    with pytest.raises(ValidationError):
        fixed.mode = "fusion"
    with pytest.raises(ValidationError):
        ModelSelection(mode="fixed", requested_model="m", fusion_tier="standard")
    with pytest.raises(ValidationError):
        ModelSelection(mode="fusion", requested_model="m", fusion_tier="standard")


def test_fixed_missing_attribution_remains_visible_as_unknown(tmp_path):
    fixed = ModelSelection(mode="fixed", requested_model="configured")
    run = run_fusion(
        tmp_path, factory=offline_factory((None,) * 4, selection=fixed)[0],
        copilot_selection_mode="fixed", copilot_model="configured",
    )
    assert run.run.model is None
    assert run.run.configured_model == "configured"
    assert run.run.observed_models == ()
    assert run.run.unattributed_turn_count == 4
    assert all(message.generation_metadata.model is None for message in run.run.messages)
    assert "**Configured compatibility label:** configured (unverified)" in run.transcript_path.read_text()
    assert "**Reported response model:** unknown" in run.transcript_path.read_text()


def test_fixed_partial_attribution_preserves_request_without_claiming_run_model(tmp_path):
    fixed = ModelSelection(mode="fixed", requested_model="configured")
    run = run_fusion(
        tmp_path, factory=offline_factory(("configured", None, "configured", None), selection=fixed)[0],
        copilot_selection_mode="fixed", copilot_model="configured",
    ).run
    assert run.model is None
    assert run.configured_model == "configured"
    assert run.observed_models == ("configured",)
    assert run.unattributed_turn_count == 2
    assert all(message.model == "configured" for message in run.messages)


def test_fixed_run_cannot_claim_configured_model_as_observed_when_unknown(tmp_path):
    fixed = ModelSelection(mode="fixed", requested_model="configured")
    run = run_fusion(
        tmp_path, factory=offline_factory((None,) * 4, selection=fixed)[0],
        copilot_selection_mode="fixed", copilot_model="configured",
    ).run
    with pytest.raises(ValueError, match="complete uniform attribution"):
        ConversationRun.model_validate({**run.model_dump(), "model": "configured"})


@pytest.mark.parametrize("status,model", [("response", None), ("missing", "m"), ("response", "fusion")])
def test_invalid_generation_attribution_is_rejected(status, model):
    with pytest.raises(ValidationError):
        GenerationMetadata(provider="copilot", model=model, model_attribution=status)


def test_fixed_metadata_rejects_contradictory_raw_response_label():
    with pytest.raises(ValidationError, match="contradicts fixed selection"):
        GenerationMetadata(
            provider="copilot", model_selection=ModelSelection(mode="fixed", requested_model="wanted"),
            model_attribution="ambiguous", response_model_label="other",
        )


def test_unknown_fusion_message_cannot_fabricate_top_level_model():
    with pytest.raises(ValidationError, match="selection policy"):
        Message(
            message_id="m", run_id="r", turn_index=0, speaker_character_id="sherlock_holmes",
            speaker_name="Sherlock Holmes", text="Reply", provider="copilot", model="fusion", timestamp=NOW,
            generation_metadata=GenerationMetadata(
                provider="copilot", model_selection=FUSION, model_attribution="missing",
            ),
        )


def test_transcript_retains_raw_evidence_when_attribution_is_unknown(tmp_path):
    from multi_agent_personalities.artifacts import save_conversation_run
    from multi_agent_personalities.models import UsageEventProvenance

    run = run_fusion(tmp_path).run
    message = run.messages[-1]
    evidence = GenerationMetadata(
        provider="copilot", model_selection=FUSION, model_attribution="ambiguous",
        response_model_label="response-label",
        usage_events=(UsageEventProvenance(model="auto", response_model="usage-label"),),
    )
    messages = (*run.messages[:-1], message.model_copy(update={"generation_metadata": evidence}))
    changed = ConversationRun.model_validate({**run.model_dump(), "messages": messages})
    directory = save_conversation_run(output_root=tmp_path / "other", run=changed)
    transcript = (directory / "transcript.md").read_text()
    assert "**Reported response model:** unknown (ambiguous)" in transcript
    assert "**Raw response model label:** response-label" in transcript
    assert "auto (response_model=usage-label)" in transcript


def test_documented_python_example_executes_offline(tmp_path, monkeypatch):
    import multi_agent_personalities.application as application

    text = (ROOT / "docs/copilot_fusion.md").read_text()
    example = text.split("```python\n", 1)[1].split("```", 1)[0]
    factory, calls, _ = offline_factory(("m",) * 6)
    service = application.run_conversation

    def offline(**kwargs):
        return service(**{**kwargs, "output_root": tmp_path}, _copilot_provider_factory=factory)

    monkeypatch.setattr(application, "run_conversation", offline)
    exec(compile(example, "copilot_fusion_example.py", "exec"), {"__name__": "__main__"})
    assert len(calls) == 6
