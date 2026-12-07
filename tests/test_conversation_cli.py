"""Tests for the importable synthetic conversation command."""

import socket
from pathlib import Path

import pytest

import multi_agent_personalities.cli.conversation as conversation_cli
from multi_agent_personalities.cli.conversation import main
from multi_agent_personalities.models import ConversationRun, Message


def arguments(output_root: Path, *extra: str) -> list[str]:
    return [
        "--characters", "sherlock", "poirot",
        "--topic", "A valuable document disappeared from a locked room.",
        "--output-root", str(output_root),
        "--run-id", "run_001",
        *extra,
    ]


def test_cli_creates_complete_six_turn_round_robin_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def reject_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)

    assert main(arguments(tmp_path)) == 0
    captured = capsys.readouterr()
    assert "Conversation completed." in captured.out
    assert "Run ID: run_001" in captured.out
    assert captured.err == ""

    directory = tmp_path / "conversations" / "runs" / "run_001"
    assert {path.name for path in directory.iterdir()} == {
        "run.json", "messages.jsonl", "transcript.md",
    }
    run = ConversationRun.model_validate_json(
        (directory / "run.json").read_text(encoding="utf-8")
    )
    messages = [
        Message.model_validate_json(line)
        for line in (directory / "messages.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert len(run.messages) == len(messages) == 6
    assert run.provider == "mock"
    assert run.model == "mock-round-robin"
    assert [message.speaker_character_id for message in messages] == [
        "sherlock_holmes", "hercule_poirot",
        "sherlock_holmes", "hercule_poirot",
        "sherlock_holmes", "hercule_poirot",
    ]
    transcript = (directory / "transcript.md").read_text(encoding="utf-8")
    assert "Sherlock Holmes" in transcript
    assert "Hercule Poirot" in transcript


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--characters", "sherlock"], "at least two characters"),
        (
            ["--characters", "sherlock", "sherlock"],
            "must not contain duplicates",
        ),
        (["--characters", "sherlock", "unknown"], "unsupported character"),
        (
            ["--characters", "sherlock", "poirot", "--provider", "openai"],
            "unsupported provider",
        ),
        (
            ["--characters", "sherlock", "poirot", "--run-id", "../outside"],
            "run_id",
        ),
    ],
)
def test_cli_returns_nonzero_for_user_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    error: str,
) -> None:
    complete_argv = [*argv, "--topic", "A mystery", "--output-root", str(tmp_path)]
    assert main(complete_argv) != 0
    captured = capsys.readouterr()
    assert error in captured.err
    assert "Conversation completed." not in captured.out


def test_cli_requires_characters_and_topic(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) != 0
    assert "required" in capsys.readouterr().err


@pytest.mark.parametrize("mode,model,tier", [
    ("fusion", None, None), ("fusion", None, "high"), ("fixed", "test-model", None),
])
def test_cli_copilot_policy_reaches_service(tmp_path, monkeypatch, mode, model, tier):
    from tests.test_fusion_conversation import offline_factory
    from multi_agent_personalities.application import run_conversation
    from multi_agent_personalities.models.model_selection import ModelSelection

    selection = ModelSelection(mode=mode, requested_model=model or "fusion",
                               fusion_tier=(tier or "standard") if mode == "fusion" else None)
    factory, calls, constructions = offline_factory((model or "actual",) * 6, selection=selection)
    captured = {}

    def offline_service(**kwargs):
        captured.update(kwargs)
        return run_conversation(**kwargs, _copilot_provider_factory=factory)

    monkeypatch.setattr(conversation_cli, "run_conversation", offline_service)
    argv = arguments(tmp_path, "--provider", "copilot", "--copilot-selection-mode", mode)
    if model:
        argv.extend(["--copilot-model", model])
    if tier:
        argv.extend(["--copilot-fusion-tier", tier])
    assert main(argv) == 0
    assert captured["copilot_selection_mode"] == mode
    assert captured["copilot_model"] == model
    assert len(calls) == 6
    assert len(constructions) == 2


def test_cli_invalid_fusion_model_fails_before_sdk(tmp_path, monkeypatch, capsys):
    from multi_agent_personalities.llm import copilot_provider

    def forbidden(*args, **kwargs):
        raise AssertionError("SDK should not start")

    monkeypatch.setattr(copilot_provider, "CopilotClient", forbidden)
    assert main(arguments(tmp_path, "--provider", "copilot", "--copilot-selection-mode", "fusion",
                          "--copilot-model", "fixed-model")) == 2
    assert "Fusion cannot be combined" in capsys.readouterr().err


def test_existing_run_returns_nonzero_without_success_text(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(arguments(tmp_path)) == 0
    capsys.readouterr()

    assert main(arguments(tmp_path)) != 0
    captured = capsys.readouterr()
    assert "already exists" in captured.err
    assert "Conversation completed." not in captured.out


def test_invalid_output_location_returns_nonzero(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_file = tmp_path / "not-a-directory"
    output_file.write_text("content", encoding="utf-8")

    assert main(arguments(output_file)) != 0
    captured = capsys.readouterr()
    assert "unable to save conversation artifacts" in captured.err
    assert "Conversation completed." not in captured.out


def test_writer_oserror_is_reported_without_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_save(**kwargs: object) -> Path:
        raise PermissionError("simulated denied write")

    monkeypatch.setattr(conversation_cli, "save_conversation_run", fail_save)
    assert main(arguments(tmp_path)) != 0
    captured = capsys.readouterr()
    assert "unable to save conversation artifacts" in captured.err
    assert "simulated denied write" in captured.err
    assert "Conversation completed." not in captured.out


def test_unexpected_writer_exception_propagates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_save(**kwargs: object) -> Path:
        raise AssertionError("programming error")

    monkeypatch.setattr(conversation_cli, "save_conversation_run", fail_save)
    with pytest.raises(AssertionError, match="programming error"):
        main(arguments(tmp_path))


def test_cli_accepts_v3_and_records_metadata(tmp_path, capsys):
    import json
    from multi_agent_personalities.prompt_variants import prompt_template_sha256

    assert main([
        "--characters", "sherlock", "poirot", "--topic", "A mystery",
        "--turn-count", "2", "--prompt-variant", "dialogue_v3",
        "--output-root", str(tmp_path), "--run-id", "v3_cli",
    ]) == 0
    payload = json.loads(next(tmp_path.rglob("run.json")).read_text())
    assert payload["prompt_variant"] == "dialogue_v3"
    assert payload["prompt_template_sha256"] == prompt_template_sha256("dialogue_v3")


def test_cli_italian_generation_and_existing_run_reuse(tmp_path, capsys):
    assert main(arguments(tmp_path, "--output-language", "it")) == 0
    captured = capsys.readouterr()
    assert "Italian transcript:" in captured.out
    directory = tmp_path / "conversations/runs/run_001"
    assert (directory / "translations/it/translation.json").is_file()
    assert main(["--translate-run", "run_001", "--output-language", "it", "--output-root", str(tmp_path)]) == 0
    assert "Reused existing translation" in capsys.readouterr().out


def test_cli_translates_existing_english_without_regeneration(tmp_path, capsys):
    assert main(arguments(tmp_path)) == 0
    capsys.readouterr()
    directory = tmp_path / "conversations/runs/run_001"
    before = (directory / "run.json").read_bytes()
    assert main(["--translate-run", "run_001", "--output-language", "it", "--output-root", str(tmp_path)]) == 0
    assert "Translation completed" in capsys.readouterr().out
    assert (directory / "run.json").read_bytes() == before


def test_cli_reports_translation_failure_with_original_run(tmp_path, monkeypatch, capsys):
    from multi_agent_personalities.application import translation_service
    from multi_agent_personalities.models import GenerationMetadata, GenerationResult

    monkeypatch.setattr(translation_service, "_mock_generation", lambda *args: GenerationResult(
        text="malformed", metadata=GenerationMetadata(provider="mock"),
    ))
    assert main(arguments(tmp_path, "--output-language", "it")) == 1
    captured = capsys.readouterr()
    assert "Run ID: run_001" in captured.out
    assert "Transcript:" in captured.out
    assert "Italian translation failed" in captured.err
    assert (tmp_path / "conversations/runs/run_001/run.json").is_file()


@pytest.mark.parametrize("extra", [
    ["--output-language", "fr"],
    ["--translate-run", "run_001"],
    ["--translate-run", "../outside", "--output-language", "it"],
])
def test_cli_invalid_language_or_existing_run_options(tmp_path, extra):
    assert main(["--output-root", str(tmp_path), *extra]) != 0
