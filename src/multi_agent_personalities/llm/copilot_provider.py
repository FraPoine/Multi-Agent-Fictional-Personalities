"""Stateless synchronous text generation through GitHub Copilot SDK 1.0.32."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory

from copilot import CopilotClient
from copilot.rpc import PermissionDecisionReject
from copilot.session_events import AssistantUsageData, SessionEvent, SessionEventType

from multi_agent_personalities.models import (
    GenerationMetadata,
    GenerationResult,
    TokenUsage,
)
from multi_agent_personalities.models.generation import (
    FusionProvenance, UsageEventProvenance,
)
from multi_agent_personalities.models.model_selection import (
    ROUTING_MODELS, resolve_model_selection,
)


def _fusion(data: object) -> FusionProvenance | None:
    value = getattr(data, "fusion", None)
    if value is None:
        return None
    return FusionProvenance(**{
        field: getattr(value, field, None)
        for field in FusionProvenance.model_fields
    })


def _concrete_model(value: str | None, data: object) -> str | None:
    fusion = getattr(data, "fusion", None)
    synthetic = getattr(fusion, "synthetic_model", None)
    if not value or value.lower() in ROUTING_MODELS or value == synthetic:
        return None
    return value


def _response_attribution(data: object, usage: list[AssistantUsageData]):
    """Use direct response attribution or an exact API-call link, never order."""
    direct = _concrete_model(getattr(data, "model", None), data)
    fusion = _fusion(data)
    source = _concrete_model(fusion.source_model, data) if fusion else None
    api_call_id = getattr(data, "api_call_id", None)
    linked = [item for item in usage if api_call_id and item.api_call_id == api_call_id]
    linked_candidates = [
        {model for value in (
            item.model, item.response_model,
            item.fusion.source_model if item.fusion else None,
        ) if (model := _concrete_model(value, item)) is not None}
        for item in linked
    ]
    linked_models = set().union(*linked_candidates)
    candidates = {model for model in (direct, source, *linked_models) if model}
    if len(candidates) > 1:
        return None, "ambiguous"
    if direct:
        return direct, "response"
    if source:
        return source, "response_fusion"
    if linked and all(linked_candidates) and len(linked_models) == 1:
        return next(iter(linked_models)), "usage_api_call"
    unresolved = usage or fusion or getattr(data, "model", None)
    return None, "ambiguous" if unresolved else "missing"


class CopilotProvider:
    """Use ambient GitHub authentication; each call owns its SDK resources.

    No client, subprocess, or authentication operation starts until generate().
    Calls block, including when invoked from an existing asyncio event loop.
    Omitting both model and selection mode preserves the SDK default. Fusion
    requires explicit selection. No retries are performed by this adapter;
    SDK-internal retries are not observable here.
    """

    def __init__(
        self, model: str | None = None, *, timeout: float = 60.0,
        selection_mode: str | None = None, fusion_tier: str | None = None,
    ) -> None:
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise ValueError("Model cannot be empty")
        if not 0 < timeout < float("inf"):
            raise ValueError("Timeout must be finite and positive")
        self._model = model
        self.model_selection = resolve_model_selection(
            model, selection_mode=selection_mode, fusion_tier=fusion_tier,
        )
        self._timeout = timeout

    def generate(self, prompt: str, *, task_name: str) -> GenerationResult:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._generate(prompt))
        # SDK objects and their event loop stay together in the worker thread.
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(self._generate(prompt))).result()

    async def _generate(self, prompt: str) -> GenerationResult:
        usage_events: list[AssistantUsageData] = []

        def on_event(event: SessionEvent) -> None:
            if (
                event.type == SessionEventType.ASSISTANT_USAGE
                and not event.agent_id
                and isinstance(event.data, AssistantUsageData)
            ):
                usage_events.append(event.data)

        # Empty mode disables instructions, plugins, memory, skills, hooks,
        # host git operations and telemetry. Its storage must be explicit.
        # A temporary home also prevents session data from surviving the call.
        with TemporaryDirectory(prefix="copilot-generation-") as directory:
            client = CopilotClient(
                mode="empty", base_directory=directory, use_logged_in_user=True,
            )
            try:
                options = {} if self._model is None else {"model": self._model}
                if self.model_selection is not None and self.model_selection.mode == "fusion":
                    options = {
                        "model": "fusion",
                        "capi": {"fusion_tier": self.model_selection.fusion_tier},
                    }
                session = await client.create_session(
                    **options,
                    available_tools=[],
                    on_permission_request=lambda *_: PermissionDecisionReject(),
                    enable_config_discovery=False,
                    mcp_servers={},
                    custom_agents=[],
                    infinite_sessions={"enabled": False},
                    streaming=False,
                    on_event=on_event,
                )
                try:
                    response = await session.send_and_wait(prompt, timeout=self._timeout)
                    if response is None:
                        raise ValueError("Copilot returned no assistant response")
                    # Usage is per API call. Aggregate only counters present on
                    # every call; never present partial totals as complete usage.
                    def total(field: str) -> int | None:
                        values = [getattr(item, field) for item in usage_events]
                        return sum(values) if values and all(v is not None for v in values) else None

                    input_tokens = total("input_tokens")
                    output_tokens = total("output_tokens")
                    reported_model, attribution = _response_attribution(response.data, usage_events)
                    if self.model_selection is not None and self.model_selection.mode == "fixed":
                        # Even unlinked contradictory usage is evidence that a
                        # fixed request did not retain the requested model.
                        observed = [getattr(response.data, "model", None)]
                        response_fusion = _fusion(response.data)
                        if response_fusion:
                            observed.extend((response_fusion.source_model, response_fusion.synthetic_model))
                        for item in usage_events:
                            observed.append(item.model)
                            observed.append(item.response_model)
                            if item.fusion:
                                observed.extend((item.fusion.source_model, item.fusion.synthetic_model))
                        if any(model and model != self.model_selection.requested_model for model in observed):
                            raise ValueError("declared model does not match Copilot generation metadata model")
                    # Completion details must belong to the response API call.
                    linked = [item for item in usage_events
                              if getattr(response.data, "api_call_id", None)
                              and item.api_call_id == response.data.api_call_id]
                    last = linked[0] if len(linked) == 1 else None
                    return GenerationResult(
                        text=response.data.content,
                        metadata=GenerationMetadata(
                            provider="copilot",
                            model=reported_model,
                            model_selection=self.model_selection,
                            model_attribution=attribution,
                            response_api_call_id=getattr(response.data, "api_call_id", None),
                            response_model_label=getattr(response.data, "model", None),
                            response_fusion=_fusion(response.data),
                            usage_events=tuple(UsageEventProvenance(
                                model=item.model, api_call_id=item.api_call_id,
                                response_model=item.response_model,
                                request_id=item.service_request_id,
                                input_tokens=item.input_tokens, output_tokens=item.output_tokens,
                                fusion=_fusion(item),
                            ) for item in usage_events),
                            usage=TokenUsage(
                                input_tokens=input_tokens, output_tokens=output_tokens,
                            ) if input_tokens is not None or output_tokens is not None else None,
                            finish_reason=last.finish_reason if last else None,
                            request_id=getattr(response.data, "service_request_id", None)
                            or (last.service_request_id if last else None),
                            latency_ms=(last.duration.total_seconds() * 1000)
                            if last and last.duration is not None and len(usage_events) == 1
                            else None,
                        ),
                    )
                finally:
                    await session.disconnect()
            finally:
                try:
                    await client.stop()
                except BaseException:
                    await client.force_stop()
                    raise
