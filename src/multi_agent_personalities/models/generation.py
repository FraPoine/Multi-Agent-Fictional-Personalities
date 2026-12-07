"""Provider-neutral schemas for successful text generation results."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator, model_validator

from multi_agent_personalities.models.model_selection import ModelSelection, ROUTING_MODELS


NonNegativeStrictInt = Annotated[int, Field(strict=True, ge=0)]
NonNegativeFloat = Annotated[float, Field(strict=True, ge=0)]


class TokenUsage(BaseModel):
    """Optional provider-reported input and output token counters."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: NonNegativeStrictInt | None = None
    output_tokens: NonNegativeStrictInt | None = None


class FusionProvenance(BaseModel):
    """Allowlisted observable routing labels; no reasoning or raw telemetry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_model: StrictStr | None = None
    synthetic_model: StrictStr | None = None
    phase_kind: StrictStr | None = None
    role: StrictStr | None = None


class UsageEventProvenance(BaseModel):
    """One ordered main-agent API usage event, which may be auxiliary."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: StrictStr | None = None
    response_model: StrictStr | None = None
    api_call_id: StrictStr | None = None
    request_id: StrictStr | None = None
    input_tokens: NonNegativeStrictInt | None = None
    output_tokens: NonNegativeStrictInt | None = None
    fusion: FusionProvenance | None = None


class GenerationMetadata(BaseModel):
    """Provider-neutral metadata for one successful generation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: StrictStr
    model: StrictStr | None = None
    usage: TokenUsage | None = None
    finish_reason: StrictStr | None = None
    request_id: StrictStr | None = None
    latency_ms: NonNegativeFloat | None = None
    retry_count: NonNegativeStrictInt = 0
    model_selection: ModelSelection | None = None
    model_attribution: Literal[
        "response", "response_fusion", "usage_api_call", "missing", "ambiguous"
    ] | None = None
    response_api_call_id: StrictStr | None = None
    response_model_label: StrictStr | None = None
    response_fusion: FusionProvenance | None = None
    usage_events: tuple[UsageEventProvenance, ...] | None = None

    @model_validator(mode="after")
    def validate_attribution(self) -> "GenerationMetadata":
        if (self.model_selection is not None and self.model_selection.mode == "fusion"
                and self.model_attribution is None):
            raise ValueError("Fusion metadata requires an attribution status")
        if self.model_attribution is not None:
            known = self.model_attribution in ("response", "response_fusion", "usage_api_call")
            if known != (self.model is not None):
                raise ValueError("model must agree with attribution status")
            if self.model is not None and self.model.lower() in ROUTING_MODELS:
                raise ValueError("routing identifiers are not response models")
        if (self.model_selection is not None and self.model_selection.mode == "fixed"
                and self.model is not None
                and self.model != self.model_selection.requested_model):
            raise ValueError("reported model contradicts fixed selection")
        if self.model_selection is not None and self.model_selection.mode == "fixed":
            observed = [self.response_model_label]
            for event in self.usage_events or ():
                observed.extend((event.model, event.response_model))
                if event.fusion is not None:
                    observed.extend((event.fusion.source_model, event.fusion.synthetic_model))
            if self.response_fusion is not None:
                observed.extend((self.response_fusion.source_model, self.response_fusion.synthetic_model))
            if any(model and model != self.model_selection.requested_model for model in observed):
                raise ValueError("usage/routing metadata contradicts fixed selection")
        return self

    @field_validator("provider", "model", "finish_reason", "request_id")
    @classmethod
    def validate_non_empty_strings(cls, value: str | None) -> str | None:
        """Reject empty supplied metadata strings without rewriting them."""

        if value is not None and not value.strip():
            raise ValueError("generation metadata strings must not be empty")
        return value


class GenerationResult(BaseModel):
    """Validated successful generated text and its structured metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: StrictStr
    metadata: GenerationMetadata

    @field_validator("text")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        """Require visible generated content while preserving exact text."""

        if not value.strip():
            raise ValueError("text must not be empty")
        return value
