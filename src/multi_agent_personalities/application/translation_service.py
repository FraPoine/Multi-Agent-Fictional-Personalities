"""Translate a persisted English conversation once, without touching its runtime."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from multi_agent_personalities.artifacts.conversation_reader import SavedConversation, load_saved_conversation
from multi_agent_personalities.artifacts.translation_writer import publish_translation, render_translation, reserve_translation
from multi_agent_personalities.llm.base import LLMProvider
from multi_agent_personalities.llm.copilot_provider import CopilotProvider
from multi_agent_personalities.llm.mock_provider import MockProvider
from multi_agent_personalities.models import ConversationRun, GenerationMetadata, GenerationResult
from multi_agent_personalities.models.model_selection import ModelSelection, resolve_model_selection
from multi_agent_personalities.models.translation import ConversationTranslation, TranslationPayload


ROOT = Path(__file__).resolve().parents[3]
PROMPT_PATH = ROOT / "prompts/translation/conversation_it_v1.md"
PROMPT_VERSION = "conversation_it_v1"
TRANSLATION_TASK = "conversation_translation"
MOCK_FIXTURE = ROOT / "tests/fixtures/conversation_translation_it.json"


class TranslationError(ValueError):
    """Translation failed; the canonical conversation remains available."""


@dataclass(frozen=True)
class TranslationResult:
    translation: ConversationTranslation
    artifact_directory: Path
    reused: bool = False

    @property
    def transcript_path(self) -> Path:
        return self.artifact_directory / "transcript.md"


def _prompt_source() -> tuple[str, str]:
    raw = PROMPT_PATH.read_bytes()
    template = raw.decode("utf-8")
    if template.count("{source_conversation_json}") != 1:
        raise TranslationError("translation prompt must contain exactly one source placeholder")
    return template, sha256(raw).hexdigest()


def _selection(run: ConversationRun) -> ModelSelection | None:
    if run.model_selection is not None:
        return run.model_selection
    # Historical configured requests may be reused, but an observed model alone
    # cannot establish what policy was requested. Never write inference to source.
    return resolve_model_selection(run.configured_model) if run.provider == "copilot" else None


def _validate_metadata(metadata: GenerationMetadata, run: ConversationRun) -> None:
    if metadata.provider != run.provider or metadata.model_selection != _selection(run):
        raise TranslationError("translation provider or model-selection policy differs from the source request")


def _validate_alignment(payload: TranslationPayload, run: ConversationRun) -> None:
    if tuple(message.message_id for message in payload.messages) != tuple(message.message_id for message in run.messages):
        raise TranslationError("translation must contain exactly the original message identifiers in order")


def load_existing_translation(source: SavedConversation) -> TranslationResult | None:
    """Read and validate an available translation. Never generate or repair it."""
    directory = source.directory / "translations/it"
    if not directory.exists():
        return None
    translation = ConversationTranslation.model_validate(json.loads(
        (directory / "translation.json").read_bytes(), object_pairs_hook=_unique_object,
    ))
    if translation.source_run_id != source.run.run_id or translation.source_artifact_sha256 != source.fingerprint:
        raise TranslationError("existing translation source fingerprint does not match; it was not overwritten")
    _, prompt_hash = _prompt_source()
    if translation.prompt_sha256 != prompt_hash:
        raise TranslationError("existing translation prompt fingerprint does not match; it was not overwritten")
    _validate_alignment(translation, source.run)
    _validate_metadata(translation.generation_metadata, source.run)
    if (directory / "transcript.md").read_bytes() != render_translation(translation, source.run).encode("utf-8"):
        raise TranslationError("existing translation transcript is inconsistent; it was not overwritten")
    return TranslationResult(translation, directory, reused=True)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise TranslationError("duplicate JSON keys in translation response")
        result[key] = value
    return result


def parse_translation(text: str, run: ConversationRun) -> TranslationPayload:
    """Accept only the requested JSON schema; no fence stripping or repair."""
    try:
        value = json.loads(text, object_pairs_hook=_unique_object)
        payload = TranslationPayload.model_validate(value)
    except ValueError as error:
        raise TranslationError("malformed or incomplete translation response") from error
    _validate_alignment(payload, run)
    return payload


def _mock_generation(prompt: str, run: ConversationRun) -> GenerationResult:
    """Use the existing MockProvider with deterministic, committed bilingual data."""
    fixture = json.loads(MOCK_FIXTURE.read_text(encoding="utf-8"))
    try:
        response = {
            "topic": fixture["topics"][run.topic],
            "messages": [{"message_id": message.message_id, "text": fixture["messages"][message.text]}
                         for message in run.messages],
        }
    except KeyError as error:
        raise TranslationError("no offline Italian fixture for this topic or message") from error
    with TemporaryDirectory(prefix="mock-translation-") as temporary:
        path = Path(temporary) / "response.json"
        path.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
        return MockProvider({TRANSLATION_TASK: path}).generate(prompt, task_name=TRANSLATION_TASK)


def _copilot_for(run: ConversationRun, factory: Callable[..., LLMProvider]) -> LLMProvider:
    selection = _selection(run)
    if selection is None:
        return factory(None)
    if selection.mode == "fusion":
        return factory("fusion", selection_mode="fusion", fusion_tier=selection.fusion_tier)
    return factory(selection.requested_model)


def translate_conversation(
    *, output_root: Path, run_id: str, provider: LLMProvider | None = None,
    timestamp: datetime | None = None,
    _copilot_provider_factory: Callable[..., LLMProvider] = CopilotProvider,
) -> TranslationResult:
    """Translate an existing canonical run into Italian or reuse valid artifacts.

    The source provider and requested selection policy are retained. The optional
    provider is an injection seam, validated through generation-time metadata.
    Failures raise without rewriting or deleting canonical artifacts.
    """
    source = load_saved_conversation(output_root=output_root, run_id=run_id)
    run = source.run
    if run.status != "completed" or any(message.error is not None for message in run.messages):
        raise TranslationError("only completed successful English conversations can be translated")
    existing = load_existing_translation(source)
    if existing is not None:
        return existing
    template, prompt_hash = _prompt_source()
    created_at = timestamp or datetime.now(timezone.utc)
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise TranslationError("translation timestamp must be timezone-aware")
    data = {
        "run_id": run.run_id, "source_language": "en", "target_language": "it", "topic": run.topic,
        "messages": [{"message_id": message.message_id, "speaker_name": message.speaker_name,
                      "speaker_character_id": message.speaker_character_id, "text": message.text}
                     for message in run.messages],
    }
    prompt = template.replace("{source_conversation_json}", json.dumps(data, ensure_ascii=False))
    with reserve_translation(source.directory) as directory:
        existing = load_existing_translation(source)
        if existing is not None:
            return existing
        try:
            if provider is not None:
                result = provider.generate(prompt, task_name=TRANSLATION_TASK)
            elif run.provider == "mock":
                result = _mock_generation(prompt, run)
            elif run.provider == "copilot":
                result = _copilot_for(run, _copilot_provider_factory).generate(prompt, task_name=TRANSLATION_TASK)
            else:
                raise TranslationError("translation requires a provider matching the saved run")
        except TranslationError:
            raise
        except Exception as error:
            raise TranslationError("Italian translation generation failed; the English conversation is preserved") from error
        _validate_metadata(result.metadata, run)
        payload = parse_translation(result.text, run)
        translation = ConversationTranslation(
            **payload.model_dump(), source_run_id=run_id, source_artifact_sha256=source.fingerprint,
            source_language="en", target_language="it", prompt_version=PROMPT_VERSION,
            prompt_sha256=prompt_hash, created_at=created_at, generation_metadata=result.metadata,
        )
        current = load_saved_conversation(output_root=output_root, run_id=run_id)
        if current.fingerprint != source.fingerprint:
            raise TranslationError("canonical source changed during translation; translation was not published")
        publish_translation(directory=directory, translation=translation, run=run)
    return TranslationResult(translation, directory)
