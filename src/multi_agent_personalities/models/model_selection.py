"""Explicit requested model policy, separate from observed response identity."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictStr, model_validator


ROUTING_MODELS = frozenset({"fusion", "auto", "hydrafusion", "hydrafusion-max"})
FusionTier = Literal["standard", "high", "max"]


class ModelSelection(BaseModel):
    """A fixed model request or an explicit Copilot Fusion request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Literal["fixed", "fusion"]
    requested_model: StrictStr
    fusion_tier: FusionTier | None = None

    @model_validator(mode="before")
    @classmethod
    def default_fusion_tier(cls, value: object) -> object:
        if isinstance(value, dict) and value.get("mode") == "fusion" and "fusion_tier" not in value:
            return {**value, "fusion_tier": "standard"}
        return value

    @model_validator(mode="after")
    def validate_policy(self) -> "ModelSelection":
        if not self.requested_model.strip():
            raise ValueError("requested_model must not be empty")
        if self.requested_model != self.requested_model.strip():
            raise ValueError("requested_model must not contain surrounding whitespace")
        if self.mode == "fixed":
            if self.requested_model.lower() in ROUTING_MODELS:
                raise ValueError("routing identifiers require explicit Fusion selection")
            if self.fusion_tier is not None:
                raise ValueError("fusion_tier is only valid in Fusion mode")
        elif self.requested_model != "fusion" or self.fusion_tier is None:
            raise ValueError("Fusion requires requested_model='fusion' and a tier")
        return self


def resolve_model_selection(
    model: str | None, *, selection_mode: str | None = None,
    fusion_tier: str | None = None,
) -> ModelSelection | None:
    """Preserve omitted SDK-default selection; never infer automatic routing.

    Explicit fixed mode requires a model. Legacy callers omitting both model
    and mode continue to use the SDK default, with no claimed fixed policy.
    """
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise ValueError("Model cannot be empty")
    if selection_mode == "fusion":
        if model not in (None, "fusion"):
            raise ValueError("Fusion cannot be combined with a fixed model")
        return ModelSelection(
            mode="fusion", requested_model="fusion",
            fusion_tier="standard" if fusion_tier is None else fusion_tier,
        )
    if fusion_tier is not None:
        raise ValueError("fusion_tier requires explicit Fusion mode")
    if selection_mode not in (None, "fixed"):
        raise ValueError("selection_mode must be fixed or fusion")
    if model is None:
        if selection_mode == "fixed":
            raise ValueError("explicit fixed mode requires a model")
        return None
    return ModelSelection(mode="fixed", requested_model=model)
