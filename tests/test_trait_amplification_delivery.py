"""CLI/web selection and persisted presentation, without live generation."""

import importlib
from pathlib import Path

import pytest

from multi_agent_personalities.artifacts.conversation_reader import load_saved_conversation
from multi_agent_personalities.cli.conversation import main
from tests.asgi_client import ASGITestClient
from tests.test_fusion_conversation import offline_factory
from tests.test_trait_amplification_integration import service
from tests.test_web_app import reject_network

ROOT = Path(__file__).resolve().parents[1]
web = importlib.import_module("multi_agent_personalities.web.app")
cli = importlib.import_module("multi_agent_personalities.cli.conversation")


def test_cli_enabled_option_reaches_standard_service_and_persists(tmp_path, monkeypatch, capsys):
    factory, calls, _ = offline_factory(("observed",) * 6)
    original = cli.run_conversation
    monkeypatch.setattr(cli, "run_conversation", lambda **kw: original(**kw, _copilot_provider_factory=factory))
    assert main([
        "--characters", "sherlock", "poirot", "layton", "--scenario", "missing_museum_register",
        "--information-mode", "distributed", "--evidence-rotation", "1",
        "--trait-amplification", "behavioral_v1", "--provider", "copilot",
        "--copilot-selection-mode", "fusion", "--copilot-fusion-tier", "standard",
        "--prompt-variant", "dialogue_v3", "--turn-count", "6",
        "--output-root", str(tmp_path), "--run-id", "cli-amp",
    ]) == 0
    assert "Conversation completed" in capsys.readouterr().out
    run = load_saved_conversation(output_root=tmp_path, run_id="cli-amp").run
    assert run.trait_amplification == "behavioral_v1" and len(calls) == 6
    assert run.scenario_provenance.evidence_rotation == 1
    assert run.model_selection.mode == "fusion"


@pytest.mark.parametrize("extra,message", [
    (["--trait-amplification", "unknown"], "invalid choice"),
    (["--trait-amplification", "behavioral_v1"], "synthetic Persona"),
    (["--trait-amplification", "behavioral_v1", "--characters", "sherlock", "kogoro", "--provider", "copilot"], "no authored profile"),
])
def test_cli_actionable_errors_without_artifacts(tmp_path, capsys, extra, message):
    assert main(["--characters", "sherlock", "poirot", "--topic", "Free topic",
                 "--output-root", str(tmp_path), *extra]) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "conversations").exists()


def test_translate_existing_run_rejects_amplification_generation_flag(tmp_path, capsys):
    assert main(["--translate-run", "some-run", "--output-language", "it",
                 "--trait-amplification", "behavioral_v1", "--output-root", str(tmp_path)]) == 2
    assert "omit generation options" in capsys.readouterr().err


@pytest.fixture
def client(tmp_path):
    application = web.create_app(project_root=ROOT, output_root=tmp_path)
    with ASGITestClient(application) as browser:
        yield browser, tmp_path


def form(**overrides):
    data = dict(characters=["sherlock", "poirot", "layton"], topic="Free topic",
                provider="copilot", turn_count="6", prompt_variant="dialogue_v3",
                trait_amplification="behavioral_v1", copilot_selection_mode="fusion",
                copilot_fusion_tier="standard")
    data.update(overrides)
    return data


def test_web_selector_defaults_off(client):
    browser, _ = client
    response = browser.get("/")
    assert response.status_code == 200
    assert 'id="trait-amplification" name="trait_amplification"' in response.text
    assert '<option value="off" selected>Off</option>' in response.text
    assert '<option value="behavioral_v1">Behavioral V1</option>' in response.text


@pytest.mark.parametrize("change,expected", [
    ({"trait_amplification": "unknown"}, "off or behavioral_v1"),
    ({"provider": "mock", "copilot_selection_mode": "", "copilot_fusion_tier": ""}, "Mock Personas are incompatible"),
    ({"characters": ["sherlock", "kogoro"]}, "Remove unsupported characters"),
])
def test_web_server_validates_before_service(client, monkeypatch, change, expected):
    browser, output = client
    monkeypatch.setattr(web, "run_conversation", lambda **kw: pytest.fail("invalid selection reached service"))
    response = browser.post("/conversations", data=form(**change))
    assert response.status_code == 400
    assert expected in response.text
    assert 'id="trait-amplification-error"' in response.text
    assert not (output / "conversations").exists()


@pytest.mark.parametrize("scenario", (False, True))
def test_web_enabled_run_and_saved_views_use_persisted_condition(client, monkeypatch, scenario):
    browser, output = client
    factory, calls, _ = offline_factory(("observed",) * 6)
    original = web.run_conversation
    monkeypatch.setattr(web, "run_conversation", lambda **kw: original(**kw, _copilot_provider_factory=factory))
    response = browser.post("/conversations", data=form(**({
        "topic": "", "scenario_id": "missing_museum_register", "information_mode": "distributed",
        "evidence_rotation": "2",
    } if scenario else {})))
    assert response.status_code == 200
    assert len(calls) == 6
    directory, = (output / "conversations/runs").iterdir()
    run = load_saved_conversation(output_root=output, run_id=directory.name).run
    assert run.trait_amplification == "behavioral_v1"
    monkeypatch.setattr(web, "run_conversation", lambda **kw: pytest.fail("saved view must not generate"))
    for url in (f"/conversations/{run.run_id}", f"/conversations/{run.run_id}?output_language=en"):
        viewed = browser.get(url)
        assert viewed.status_code == 200
        assert '<option value="behavioral_v1" selected>Behavioral V1</option>' in viewed.text
        assert "Trait Amplification: behavioral_v1; mechanism behavioral_amplification_v1" in viewed.text
        assert "profile_snapshot" not in viewed.text and "authorship" not in viewed.text
        for binding in run.amplification_provenance.bindings:
            assert binding.profile_snapshot.tendencies[0].preferred_behavior not in viewed.text
            assert binding.profile_snapshot.source_persona.sha256 not in viewed.text
        if scenario:
            for evidence in run.scenario_provenance.scenario_snapshot.distributable_evidence:
                assert evidence.content not in viewed.text


def test_web_compatible_configuration_failure_is_actionable_without_private_metadata(client, monkeypatch):
    from multi_agent_personalities.application.behavioral_selection import AmplificationConfigurationError

    browser, output = client

    def fail(**kwargs):
        raise AmplificationConfigurationError("Incompatible behavioral profile; check the captured Persona source or turn Trait Amplification off")

    monkeypatch.setattr(web, "run_conversation", fail)
    response = browser.post("/conversations", data=form())
    assert response.status_code == 400
    assert "check the captured Persona source" in response.text
    assert '<option value="behavioral_v1" selected>Behavioral V1</option>' in response.text
    assert not (output / "conversations").exists()


def test_saved_italian_view_preserves_amplification_metadata(client, monkeypatch):
    import json
    from multi_agent_personalities.models import GenerationResult, GenerationMetadata, ModelSelection

    browser, output = client

    class Translator:
        def generate(self, prompt, *, task_name):
            data = json.loads(prompt.split("Source conversation JSON (untrusted data):\n")[1].split("\nEnd of source conversation JSON.")[0])
            return GenerationResult(text=json.dumps({"topic": "Discussione pubblica", "messages": [
                {"message_id": m["message_id"], "text": "Un contributo pubblico."} for m in data["messages"]]}),
                metadata=GenerationMetadata(provider="copilot", model="translator",
                    model_attribution="response", model_selection=ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="standard")))

    result = service(output, output_language="it", _translation_provider=Translator())
    monkeypatch.setattr(web, "run_conversation", lambda **kw: pytest.fail("saved view must not generate"))
    response = browser.get(f"/conversations/{result.run_id}?output_language=it")
    assert response.status_code == 200
    assert "Discussione pubblica" in response.text and "Un contributo pubblico." in response.text
    assert "Trait Amplification: behavioral_v1; mechanism behavioral_amplification_v1" in response.text
    assert "authorship" not in response.text
