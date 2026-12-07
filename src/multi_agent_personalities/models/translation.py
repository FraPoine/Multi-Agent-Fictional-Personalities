"""Derived presentation artifacts; canonical messages remain English."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from multi_agent_personalities.models.generation import GenerationMetadata
from multi_agent_personalities.models.identifiers import validate_run_id


OutputLanguage = Literal["en", "it"]
Sha256 = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]


def validate_output_language(value: str) -> OutputLanguage:
    if value not in ("en", "it"):
        raise ValueError("output_language must be en or it")
    return value


class TranslatedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: StrictStr
    text: StrictStr

    @field_validator("message_id", "text")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("translation content must not be empty")
        return value


class TranslationPayload(BaseModel):
    """Strict model response; alignment with the source is checked separately."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    topic: StrictStr
    messages: tuple[TranslatedMessage, ...] = Field(min_length=1)

    @field_validator("topic")
    @classmethod
    def require_topic(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("translated topic must not be empty")
        return value

    @field_validator("messages")
    @classmethod
    def unique_messages(cls, value: tuple[TranslatedMessage, ...]) -> tuple[TranslatedMessage, ...]:
        ids = [message.message_id for message in value]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate translated message identifiers")
        return value


class ConversationTranslation(TranslationPayload):
    source_run_id: StrictStr
    source_artifact_sha256: Sha256
    source_language: Literal["en"]
    target_language: Literal["it"]
    prompt_version: Literal["conversation_it_v1"]
    prompt_sha256: Sha256
    created_at: datetime
    generation_metadata: GenerationMetadata

    @field_validator("source_run_id")
    @classmethod
    def require_run_id(cls, value: str) -> str:
        return validate_run_id(value)

    @field_validator("created_at")
    @classmethod
    def require_offset(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("translation timestamp must be timezone-aware")
        return value
