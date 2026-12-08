"""CLI/web integration uses server-owned scenarios and public presentation only."""

import importlib
from pathlib import Path

import pytest

from multi_agent_personalities.cli.conversation import main
from multi_agent_personalities.artifacts.conversation_reader import load_saved_conversation
from tests.asgi_client import ASGITestClient
from tests.test_web_app import reject_network  # Reuse the sandbox-safe route fixture.

ROOT = Path(__file__).resolve().parents[1]
web = importlib.import_module("multi_agent_personalities.web.app")


@pytest.mark.parametrize("mode,rotation,language", [("shared", 0, "en"), ("distributed", 0, "en"),
                                                  ("distributed", 1, "en"), ("distributed", 2, "it")])
def test_cli_scenario_modes_rotation_and_language(tmp_path, capsys, mode, rotation, language):
    assert main([
        "--characters", "sherlock", "poirot", "layton", "--scenario", "missing_museum_register",
        "--information-mode", mode, "--evidence-rotation", str(rotation), "--output-language", language,
        "--prompt-variant", "dialogue_v3", "--output-root", str(tmp_path), "--run-id", "cli-scenario",
    ]) == 0
    assert "Conversation completed." in capsys.readouterr().out
    source = load_saved_conversation(output_root=tmp_path, run_id="cli-scenario")
    assert source.run.scenario_provenance.evidence_rotation == rotation
    assert source.run.scenario_provenance.information_mode == mode
    assert (source.directory / "translations/it/translation.json").exists() == (language == "it")


def test_cli_discovery_is_public(capsys):
    assert main(["--list-scenarios"]) == 0
    output = capsys.readouterr().out
    assert "missing_museum_register" in output and "apprentices_mistake" in output
    assert "package_a" not in output and "correct_explanation" not in output


@pytest.mark.parametrize("extra", [
    ["--scenario", "unknown"],
    ["--scenario", "missing_museum_register", "--topic", "Override"],
    ["--scenario", "missing_museum_register", "--evidence-rotation", "-1"],
    ["--topic", "Free topic", "--information-mode", "distributed"],
])
def test_cli_invalid_scenario_configuration_never_publishes(tmp_path, extra):
    assert main(["--characters", "sherlock", "poirot", "layton", "--output-root", str(tmp_path), *extra]) == 2
    assert not (tmp_path / "conversations").exists()


@pytest.fixture
def client(tmp_path):
    application = web.create_app(project_root=ROOT, output_root=tmp_path / "outputs")
    with ASGITestClient(application) as client:
        yield client, tmp_path / "outputs"


def form(**overrides):
    data = {"characters": ["sherlock", "poirot", "layton"], "scenario_id": "missing_museum_register",
            "information_mode": "distributed", "evidence_rotation": "1", "turn_count": "6",
            "prompt_variant": "dialogue_v3", "provider": "mock"}
    data.update(overrides)
    return data


@pytest.mark.parametrize("mode,language", [("shared", "en"), ("distributed", "en"), ("distributed", "it")])
def test_web_scenario_generation_saved_view_and_language_switching(client, mode, language):
    browser, output = client
    response = browser.post("/conversations", data=form(information_mode=mode, output_language=language))
    assert response.status_code == 200
    run_dir, = (output / "conversations/runs").iterdir()
    run = load_saved_conversation(output_root=output, run_id=run_dir.name).run
    assert run.scenario_provenance.information_mode == mode
    assert run.scenario_provenance.evidence_rotation == 1
    canonical = {name: (run_dir / name).read_bytes() for name in ("run.json", "messages.jsonl", "transcript.md")}
    for url in (f"/conversations/{run.run_id}", f"/conversations/{run.run_id}?output_language={language}"):
        viewed = browser.get(url)
        assert viewed.status_code == 200
        assert "The Missing Museum Register" in viewed.text
        assert "Rotation 1" in viewed.text
        assert 'value="missing_museum_register" selected' in viewed.text
        assert 'value="dialogue_v3" selected' in viewed.text
        for evidence in run.scenario_provenance.scenario_snapshot.distributable_evidence:
            assert evidence.content not in viewed.text
            assert evidence.source not in viewed.text
        assert "prompt_sources" not in viewed.text and "correct_explanation" not in viewed.text
    assert all((run_dir / name).read_bytes() == raw for name, raw in canonical.items())
    home = browser.get("/")
    assert home.status_code == 200
    assert "Free-topic conversation" in home.text and "The Apprentice" in home.text
    assert run.scenario_provenance.scenario_snapshot.public_background in home.text
    assert "package_a" not in home.text


@pytest.mark.parametrize("extra", [
    {"scenario_id": "../../ground_truth/private.yaml"},
    {"scenario_id": "missing_museum_register_v1.yaml"},
    {"characters": ["sherlock", "poirot"]},
    {"characters": ["sherlock", "poirot", "layton", "kogoro"]},
    {"topic": "arbitrary override"}, {"evidence_rotation": "-1"},
    {"evidence_rotation": "1.5"}, {"evidence_rotation": "NaN"},
    {"information_mode": "invalid"},
    {"scenario_id": "", "topic": "Free topic", "information_mode": "distributed"},
])
def test_invalid_web_configuration_fails_before_service(client, monkeypatch, extra):
    browser, output = client
    monkeypatch.setattr(web, "run_conversation", lambda **kw: pytest.fail("invalid form reached service"))
    response = browser.post("/conversations", data=form(**extra))
    assert response.status_code == 400
    assert "Select an available scenario" in response.text
    assert not (output / "conversations").exists()


def test_web_copilot_fusion_standard_scenario_uses_production_service(client, monkeypatch):
    from tests.test_fusion_conversation import offline_factory

    browser, output = client
    factory, calls, constructions = offline_factory(("observed",) * 6)
    service = web.run_conversation
    monkeypatch.setattr(web, "run_conversation", lambda **kw: service(**kw, _copilot_provider_factory=factory))
    response = browser.post("/conversations", data=form(
        provider="copilot", copilot_selection_mode="fusion", copilot_fusion_tier="standard"))
    assert response.status_code == 200
    assert len(calls) == 6 and len(constructions) == 3
    run_dir, = (output / "conversations/runs").iterdir()
    run = load_saved_conversation(output_root=output, run_id=run_dir.name).run
    assert run.model_selection.mode == "fusion"
    assert run.model_selection.fusion_tier == "standard"
    assert run.scenario_provenance.information_mode == "distributed"
