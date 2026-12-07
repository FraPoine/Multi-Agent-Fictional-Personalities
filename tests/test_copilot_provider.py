"""Offline adapter tests: no SDK client is ever started."""

import asyncio
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from pydantic import ValidationError
from copilot import CopilotClient
from copilot.session import CopilotSession
from copilot.session_events import AssistantUsageData, SessionEventType

from multi_agent_personalities.llm import copilot_provider
from multi_agent_personalities.llm.copilot_provider import CopilotProvider


@pytest.fixture
def sdk(monkeypatch):
    clients = []
    sessions = []
    options = []
    events = []
    response_data = SimpleNamespace(content="  A deduction.\n")

    def factory(**kwargs):
        client = create_autospec(CopilotClient, instance=True)
        session = create_autospec(CopilotSession, instance=True)
        session.send_and_wait.return_value = SimpleNamespace(
            data=response_data,
        )

        async def create(**config):
            options.append(config)
            for data, agent_id in events:
                config["on_event"](SimpleNamespace(
                    type=SessionEventType.ASSISTANT_USAGE, data=data, agent_id=agent_id,
                ))
            return session

        client.create_session.side_effect = create
        clients.append((client, kwargs))
        sessions.append(session)
        return client

    monkeypatch.setattr(copilot_provider, "CopilotClient", factory)
    return SimpleNamespace(clients=clients, sessions=sessions, options=options, events=events, response_data=response_data)


def test_success_defaults_and_disabled_capabilities(sdk):
    provider = CopilotProvider()
    assert sdk.clients == []
    result = provider.generate("Prompt", task_name="agent_reply")
    assert result.text == "  A deduction.\n"
    assert result.metadata.model_dump() == {
        "provider": "copilot", "model": None, "usage": None,
        "finish_reason": None, "request_id": None, "latency_ms": None,
        "retry_count": 0,
        "model_selection": None, "model_attribution": "missing",
        "response_api_call_id": None, "response_model_label": None, "response_fusion": None, "usage_events": (),
    }
    config = sdk.options[0]
    assert "model" not in config
    assert config["available_tools"] == []
    assert config["mcp_servers"] == {}
    assert config["custom_agents"] == []
    assert config["enable_config_discovery"] is False
    assert config["infinite_sessions"] == {"enabled": False}
    assert config["streaming"] is False
    assert config["on_permission_request"](None, None).kind == "reject"
    client, kwargs = sdk.clients[0]
    assert kwargs["mode"] == "empty"
    assert kwargs["use_logged_in_user"] is True
    assert not Path(kwargs["base_directory"]).exists()
    sdk.sessions[0].send_and_wait.assert_awaited_once_with("Prompt", timeout=60.0)
    sdk.sessions[0].disconnect.assert_awaited_once()
    client.stop.assert_awaited_once()


def test_metadata_mapping(sdk):
    sdk.response_data.api_call_id = "call-1"
    sdk.events.append((AssistantUsageData(
        model="reported-model", input_tokens=0, output_tokens=12,
        api_call_id="call-1",
        finish_reason="stop", service_request_id="service-123",
        duration=timedelta(milliseconds=125),
    ), None))
    result = CopilotProvider(model="reported-model", timeout=9).generate("P", task_name="t")
    assert sdk.options[0]["model"] == "reported-model"
    assert result.metadata.model == "reported-model"
    assert result.metadata.model_selection.requested_model == "reported-model"
    assert result.metadata.model_attribution == "usage_api_call"
    assert result.metadata.usage.input_tokens == 0
    assert result.metadata.usage.output_tokens == 12
    assert result.metadata.finish_reason == "stop"
    assert result.metadata.request_id == "service-123"
    assert result.metadata.latency_ms == 125
    sdk.sessions[0].send_and_wait.assert_awaited_once_with("P", timeout=9)


def test_partial_usage_and_subagent_events(sdk):
    sdk.events.extend([
        (AssistantUsageData(model="ignored", input_tokens=999), "subagent"),
        (AssistantUsageData(model="actual", output_tokens=4), None),
    ])
    metadata = CopilotProvider().generate("P", task_name="t").metadata
    assert metadata.model is None
    assert metadata.model_attribution == "ambiguous"
    assert [item.model for item in metadata.usage_events] == ["actual"]
    assert metadata.usage.input_tokens is None
    assert metadata.usage.output_tokens == 4
    assert metadata.request_id is None


def test_multiple_usage_events_do_not_invent_partial_totals(sdk):
    sdk.events.extend([
        (AssistantUsageData(model="m", input_tokens=10, output_tokens=2), None),
        (AssistantUsageData(model="m", input_tokens=20), None),
    ])
    metadata = CopilotProvider().generate("P", task_name="t").metadata
    assert metadata.usage.input_tokens == 30
    assert metadata.usage.output_tokens is None
    assert metadata.latency_ms is None


@pytest.mark.parametrize("content", [None, "", " \n\t"])
def test_empty_response_cleans_up(sdk, monkeypatch, content):
    original = copilot_provider.CopilotClient

    def factory(**kwargs):
        client = original(**kwargs)
        sdk.sessions[-1].send_and_wait.return_value = (
            None if content is None else SimpleNamespace(data=SimpleNamespace(content=content))
        )
        return client

    monkeypatch.setattr(copilot_provider, "CopilotClient", factory)
    with pytest.raises((ValueError, ValidationError)):
        CopilotProvider().generate("P", task_name="t")
    sdk.sessions[0].disconnect.assert_awaited_once()
    sdk.clients[0][0].stop.assert_awaited_once()


@pytest.mark.parametrize("stage", ["create", "send", "timeout", "disconnect", "stop"])
def test_sdk_failures_propagate_and_cleanup_is_attempted(sdk, monkeypatch, stage):
    original = copilot_provider.CopilotClient
    failure = TimeoutError("SDK failure") if stage == "timeout" else RuntimeError("SDK failure")

    def factory(**kwargs):
        client = original(**kwargs)
        target = {
            "create": client.create_session,
            "send": sdk.sessions[-1].send_and_wait,
            "timeout": sdk.sessions[-1].send_and_wait,
            "disconnect": sdk.sessions[-1].disconnect,
            "stop": client.stop,
        }[stage]
        target.side_effect = failure
        return client

    monkeypatch.setattr(copilot_provider, "CopilotClient", factory)
    with pytest.raises((RuntimeError, TimeoutError), match="SDK failure"):
        CopilotProvider().generate("P", task_name="t")
    client, kwargs = sdk.clients[0]
    client.stop.assert_awaited_once()
    if stage != "create":
        sdk.sessions[0].disconnect.assert_awaited_once()
    if stage == "stop":
        client.force_stop.assert_awaited_once()
    assert not Path(kwargs["base_directory"]).exists()


def test_session_isolation_and_calls_from_running_loop(sdk):
    provider = CopilotProvider()
    provider.generate("First", task_name="same")

    async def call():
        return provider.generate("Second", task_name="same")

    asyncio.run(call())
    assert len(sdk.clients) == len(sdk.sessions) == 2
    assert sdk.clients[0][1]["base_directory"] != sdk.clients[1][1]["base_directory"]
    for session in sdk.sessions:
        session.disconnect.assert_awaited_once()


def test_empty_prompt_does_not_start_sdk(sdk):
    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        CopilotProvider().generate("  ", task_name="t")
    assert sdk.clients == []


@pytest.mark.parametrize("kwargs", [
    {"model": ""}, {"model": " "}, {"timeout": 0}, {"timeout": -1},
    {"timeout": float("inf")}, {"timeout": float("nan")},
])
def test_invalid_configuration(sdk, kwargs):
    with pytest.raises(ValueError):
        CopilotProvider(**kwargs)
    assert sdk.clients == []


def test_requested_model_is_not_fabricated_as_reported_metadata(sdk):
    result = CopilotProvider(model="requested").generate("P", task_name="t")
    assert sdk.options[0]["model"] == "requested"
    assert result.metadata.model is None


@pytest.mark.parametrize("tier", [None, "standard", "high", "max"])
def test_explicit_fusion_session_options_and_cleanup(sdk, tier):
    result = CopilotProvider(selection_mode="fusion", fusion_tier=tier).generate("P", task_name="t")
    assert sdk.options[0]["model"] == "fusion"
    assert sdk.options[0]["capi"] == {"fusion_tier": tier or "standard"}
    assert result.metadata.model_selection.mode == "fusion"
    assert result.metadata.model_selection.requested_model == "fusion"
    assert result.metadata.model_selection.fusion_tier == (tier or "standard")
    assert result.metadata.model is None
    assert result.metadata.model_attribution == "missing"
    assert len(sdk.clients) == len(sdk.sessions) == 1
    sdk.sessions[0].disconnect.assert_awaited_once()
    sdk.clients[0][0].stop.assert_awaited_once()


@pytest.mark.parametrize("kwargs", [
    {"selection_mode": "fixed"}, {"selection_mode": "unknown"},
    {"model": "fusion"}, {"model": "auto"},
    {"model": "m", "fusion_tier": "standard"},
    {"model": "m", "selection_mode": "fusion"},
    {"selection_mode": "fusion", "fusion_tier": "invalid"},
])
def test_invalid_selection_never_starts_sdk(sdk, kwargs):
    with pytest.raises(ValueError):
        CopilotProvider(**kwargs)
    assert sdk.clients == []


def test_explicit_fixed_options_and_missing_attribution(sdk):
    metadata = CopilotProvider(model="m", selection_mode="fixed").generate("P", task_name="t").metadata
    assert sdk.options[0]["model"] == "m"
    assert "capi" not in sdk.options[0]
    assert metadata.model_selection.mode == "fixed"
    assert metadata.model is None
    assert metadata.model_attribution == "missing"


@pytest.mark.parametrize("contradiction", ["response", "first_usage", "response_model"])
def test_fixed_contradictions_are_rejected_without_retry(sdk, contradiction):
    sdk.response_data.model = "wanted"
    if contradiction == "response":
        sdk.response_data.model = "other"
    elif contradiction == "first_usage":
        sdk.events.extend([(AssistantUsageData(model="other"), None),
                           (AssistantUsageData(model="wanted"), None)])
    else:
        sdk.events.append((AssistantUsageData(model="wanted", response_model="other"), None))
    with pytest.raises(ValueError, match="declared model does not match"):
        CopilotProvider(model="wanted").generate("P", task_name="t")
    assert len(sdk.clients) == 1
    sdk.sessions[0].send_and_wait.assert_awaited_once()
    sdk.sessions[0].disconnect.assert_awaited_once()
    sdk.clients[0][0].stop.assert_awaited_once()


def test_fusion_response_attribution_does_not_use_last_usage(sdk):
    sdk.response_data.api_call_id = "visible"
    sdk.events.extend([
        (AssistantUsageData(model="gpt-6-luna", api_call_id="visible", input_tokens=3, output_tokens=2), None),
        (AssistantUsageData(model="mai-code-2-flash", api_call_id="auxiliary", input_tokens=5, output_tokens=1), None),
    ])
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model == "gpt-6-luna"
    assert metadata.model_attribution == "usage_api_call"
    assert metadata.response_api_call_id == "visible"
    assert [(item.model, item.api_call_id) for item in metadata.usage_events] == [
        ("gpt-6-luna", "visible"), ("mai-code-2-flash", "auxiliary"),
    ]
    assert metadata.usage.input_tokens == 8
    assert metadata.usage.output_tokens == 3


@pytest.mark.parametrize("models", [("a",), ("a", "a"), ("a", "b")])
def test_unlinked_usage_never_invents_response_identity(sdk, models):
    sdk.events.extend((AssistantUsageData(model=model), None) for model in models)
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model is None
    assert metadata.model_attribution == "ambiguous"
    assert [item.model for item in metadata.usage_events] == list(models)


def test_direct_response_attribution_and_unrelated_usage(sdk):
    sdk.response_data.model = "response-model"
    sdk.events.append((AssistantUsageData(model="auxiliary"), None))
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model == "response-model"
    assert metadata.model_attribution == "response"


def test_conflicting_linked_attribution_remains_ambiguous(sdk):
    sdk.response_data.model = "a"
    sdk.response_data.api_call_id = "same"
    sdk.events.append((AssistantUsageData(model="b", api_call_id="same"), None))
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model is None
    assert metadata.model_attribution == "ambiguous"
    assert metadata.response_model_label == "a"


def test_routing_label_is_not_concrete_response_model(sdk):
    sdk.response_data.model = "fusion"
    sdk.response_data.api_call_id = "call"
    sdk.events.append((AssistantUsageData(model="auto", response_model="actual", api_call_id="call"), None))
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model == "actual"
    assert metadata.usage_events[0].model == "auto"
    assert metadata.usage_events[0].response_model == "actual"


def test_fusion_source_attribution_preserves_only_allowlisted_labels(sdk):
    sdk.response_data.model = "synthetic-fusion"
    sdk.response_data.fusion = SimpleNamespace(
        source_model="actual", synthetic_model="synthetic-fusion",
        phase_kind="commit", role="synthesizer", reasoning_text="never persist",
    )
    metadata = CopilotProvider(selection_mode="fusion").generate("P", task_name="t").metadata
    assert metadata.model == "actual"
    assert metadata.model_attribution == "response_fusion"
    assert metadata.response_fusion.role == "synthesizer"
    assert "never persist" not in metadata.model_dump_json()


def test_complete_fusion_conversation_through_mocked_sdk(sdk, monkeypatch, tmp_path):
    from multi_agent_personalities.application import run_conversation
    from multi_agent_personalities.models import ConversationRun

    models = ["gpt-6-luna", "mai-code-2-flash", "gpt-6-luna", None]
    original = copilot_provider.CopilotClient

    def factory(**kwargs):
        sdk.response_data.model = models[len(sdk.clients)]
        return original(**kwargs)

    monkeypatch.setattr(copilot_provider, "CopilotClient", factory)
    result = run_conversation(
        character_slugs=["sherlock", "poirot", "layton"], topic="T", turn_count=4,
        provider="copilot", copilot_selection_mode="fusion", prompt_variant="dialogue_v3",
        output_root=tmp_path,
    )
    assert [message.model for message in result.run.messages] == models
    assert result.run.model is None
    assert result.run.unattributed_turn_count == 1
    assert len(sdk.sessions) == 4
    assert all(config["capi"] == {"fusion_tier": "standard"} for config in sdk.options)
    assert all(not Path(kwargs["base_directory"]).exists() for _, kwargs in sdk.clients)
    assert ConversationRun.model_validate_json((result.artifact_directory / "run.json").read_text()) == result.run
