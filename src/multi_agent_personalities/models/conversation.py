"""Schema for complete multi-agent conversation runs."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from multi_agent_personalities.prompt_variants import PromptVariant
from multi_agent_personalities.models.message import Message
from multi_agent_personalities.models.model_selection import ModelSelection


NonEmptyStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]


class PersonaSource(BaseModel):
    """Fingerprint of the exact bytes used to load a participant."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    character_id: NonEmptyStr
    path: NonEmptyStr
    sha256: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


class ConversationRun(BaseModel):
    """An immutable, validated snapshot of a multi-agent conversation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: NonEmptyStr
    topic: NonEmptyStr
    character_ids: tuple[NonEmptyStr, ...] = Field(min_length=2)
    turn_count: int
    seed: int
    provider: NonEmptyStr
    model: StrictStr | None = None
    created_at: datetime
    status: Literal["running", "completed", "failed"]
    messages: tuple[Message, ...] = ()
    prompt_variant: PromptVariant | None = None
    prompt_template_sha256: Annotated[
        str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")
    ] | None = None
    persona_sources: tuple[PersonaSource, ...] | None = None
    configured_model: StrictStr | None = None
    model_selection: ModelSelection | None = None
    observed_models: tuple[NonEmptyStr, ...] | None = None
    unattributed_turn_count: Annotated[int, Field(strict=True, ge=0)] | None = None

    @field_validator("character_ids")
    @classmethod
    def validate_unique_character_ids(
        cls,
        value: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Reject ambiguous participant lists."""
        if len(value) != len(set(value)):
            raise ValueError("character_ids must not contain duplicates")
        return value

    @field_validator("turn_count")
    @classmethod
    def validate_turn_count(cls, value: int) -> int:
        """Require at least one configured turn."""
        if value <= 0:
            raise ValueError("turn_count must be greater than zero")
        return value

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        """Require an explicit UTC offset."""
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_messages(self) -> "ConversationRun":
        """Ensure stored messages are consistent with their parent run."""
        if (self.prompt_variant is None) != (self.prompt_template_sha256 is None):
            raise ValueError(
                "prompt variant and template hash must be supplied together"
            )
        if self.persona_sources is not None:
            if tuple(item.character_id for item in self.persona_sources) != self.character_ids:
                raise ValueError("persona sources must match participant order")
        fusion = self.model_selection is not None and self.model_selection.mode == "fusion"
        if self.model_selection is None and any(
            message.generation_metadata is not None
            and message.generation_metadata.model_selection is not None
            and message.generation_metadata.model_selection.mode == "fusion"
            for message in self.messages
        ):
            raise ValueError("Fusion messages require an explicit run selection policy")
        if self.model_selection is not None:
            if self.provider != "copilot":
                raise ValueError("explicit model selection requires Copilot")
            if self.configured_model != self.model_selection.requested_model:
                raise ValueError("configured model must match the selection policy")
            for message in self.messages:
                metadata = message.generation_metadata
                if fusion and (metadata is None or metadata.model_selection != self.model_selection):
                    raise ValueError("Fusion messages must declare the run selection policy")
                if metadata is not None and metadata.model_selection not in (None, self.model_selection):
                    raise ValueError("message selection policy must match the run")
                if fusion and message.model != metadata.model:
                    raise ValueError("Fusion message model must match response attribution")
        if self.model_selection is None and self.configured_model is not None and (not self.configured_model.strip() or self.configured_model != self.model):
            raise ValueError("configured model must match the run model")
        reported = tuple(dict.fromkeys(
            message.generation_metadata.model for message in self.messages
            if message.generation_metadata is not None and message.generation_metadata.model is not None
        ))
        unknown = sum(message.generation_metadata is None or message.generation_metadata.model is None
                      for message in self.messages)
        if self.observed_models is not None or self.unattributed_turn_count is not None or fusion:
            if self.observed_models != reported or self.unattributed_turn_count != unknown:
                raise ValueError("observed model summary must match message attribution")
        if self.model_selection is not None:
            expected_model = reported[0] if len(reported) == 1 and not unknown else None
            if self.model != expected_model:
                raise ValueError("run model must reflect complete uniform attribution")
        message_ids = [message.message_id for message in self.messages]
        if len(message_ids) != len(set(message_ids)):
            raise ValueError("message_id values must be unique")

        if any(message.run_id != self.run_id for message in self.messages):
            raise ValueError("all messages must belong to the conversation run_id")

        if any(message.provider != self.provider for message in self.messages):
            raise ValueError("all messages must match the conversation provider")

        expected_message_model = (self.model_selection.requested_model
                                  if self.model_selection is not None and not fusion
                                  else self.model)
        if not fusion and any(message.model != expected_message_model for message in self.messages):
            raise ValueError("all messages must match the conversation model")

        turn_indexes = [message.turn_index for message in self.messages]
        if any(
            not 0 <= turn_index < self.turn_count
            for turn_index in turn_indexes
        ):
            raise ValueError(
                "message turn_index values must be between zero and "
                "turn_count - 1"
            )

        expected_indexes = list(range(len(self.messages)))
        if turn_indexes != expected_indexes:
            raise ValueError(
                "messages must contain a chronological sequence starting "
                "from turn zero"
            )

        if any(
            message.speaker_character_id not in self.character_ids
            for message in self.messages
        ):
            raise ValueError(
                "all message speakers must be conversation participants"
            )

        if len(self.messages) > self.turn_count:
            raise ValueError("number of messages must not exceed turn_count")

        if (
            self.status == "completed"
            and len(self.messages) != self.turn_count
        ):
            raise ValueError(
                "completed conversations must contain turn_count messages"
            )

        return self
