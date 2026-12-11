"""Application orchestration for persisted multi-agent conversations."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import hashlib
import logging
from typing import Literal

from pydantic import ValidationError

from multi_agent_personalities.prompt_variants import validate_prompt_variant
from multi_agent_personalities.behavioral_prompt_sources import TraitAmplification, validate_trait_amplification
from multi_agent_personalities.models.behavioral_run import CapturedPersona
from multi_agent_personalities.application.behavioral_selection import resolve_behavioral_profiles, AmplificationConfigurationError
from multi_agent_personalities.scenario_execution import ScenarioSelection, resolve_scenario
from multi_agent_personalities.scenario_information import cyclic_allocation
from multi_agent_personalities.artifacts import save_conversation_run
from multi_agent_personalities.llm import MockProvider
from multi_agent_personalities.llm.base import LLMProvider
from multi_agent_personalities.llm.copilot_provider import CopilotProvider
from multi_agent_personalities.models import (
    ConversationRun,
    Persona,
    validate_run_id,
)
from multi_agent_personalities.models.conversation import PersonaSource
from multi_agent_personalities.models.model_selection import resolve_model_selection
from multi_agent_personalities.models.translation import validate_output_language
from multi_agent_personalities.application.translation_service import TranslationError, TranslationResult, translate_conversation
from multi_agent_personalities.pipeline import character_registry
from multi_agent_personalities.simulation import (
    ConversationParticipant,
    RoundRobinSelector,
    SpeakerSelector,
    simulate_chat,
)


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_ARTIFACT_FILENAMES = ("run.json", "messages.jsonl", "transcript.md")
_SaveConversationRun = Callable[..., Path]
_CopilotProviderFactory = Callable[..., LLMProvider]
_SUPPORTED_PROVIDERS = ("mock", "copilot")
_MIN_LIVE_TURNS = 2
_MAX_LIVE_TURNS = 12
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConversationResult:
    """A completed conversation and the directory containing its artifacts."""

    run: ConversationRun
    artifact_directory: Path
    output_language: Literal["en", "it"] = "en"
    translation: TranslationResult | None = None
    translation_error: str | None = None

    @property
    def run_id(self) -> str:
        """Return the validated run identifier."""
        return self.run.run_id

    @property
    def artifact_paths(self) -> tuple[Path, ...]:
        """Return the three canonical conversation artifact paths."""
        return tuple(
            self.artifact_directory / filename
            for filename in _ARTIFACT_FILENAMES
        )

    @property
    def transcript_path(self) -> Path:
        """Return the human-readable transcript path."""
        return self.artifact_directory / "transcript.md"

    @property
    def presentation_transcript_path(self) -> Path:
        if self.output_language == "it" and self.translation is not None:
            return self.translation.transcript_path
        return self.transcript_path


def _present_conversation(
    *, run: ConversationRun, directory: Path, output_root: Path,
    output_language: Literal["en", "it"], provider: LLMProvider | None,
) -> ConversationResult:
    if output_language == "en":
        return ConversationResult(run=run, artifact_directory=directory)
    try:
        translation = translate_conversation(output_root=output_root, run_id=run.run_id, provider=provider)
    except Exception as error:
        logger.warning("Italian translation failed for %s (%s); English artifacts retained", run.run_id, type(error).__name__)
        reason = f" {error}" if isinstance(error, TranslationError) else ""
        return ConversationResult(
            run=run, artifact_directory=directory, output_language="it",
            translation_error="Italian translation failed. The completed English conversation and its artifacts are preserved." + reason,
        )
    return ConversationResult(run=run, artifact_directory=directory, output_language="it", translation=translation)


def _load_mock_participants(
    character_slugs: Sequence[str],
    project_root: Path,
) -> list[ConversationParticipant]:
    if isinstance(character_slugs, (str, bytes)) or not isinstance(
        character_slugs, Sequence
    ):
        raise ValueError("character_slugs must be a sequence of strings")
    if any(not isinstance(slug, str) for slug in character_slugs):
        raise ValueError("character_slugs must contain only strings")
    if len(character_slugs) < 2:
        raise ValueError("at least two characters are required")
    if len(character_slugs) != len(set(character_slugs)):
        raise ValueError("characters must not contain duplicates")

    registry = character_registry(project_root)
    unsupported = [slug for slug in character_slugs if slug not in registry]
    if unsupported:
        supported = ", ".join(registry)
        raise ValueError(
            f"unsupported character: {unsupported[0]!r}. Supported: {supported}"
        )

    participants: list[ConversationParticipant] = []
    for slug in character_slugs:
        config = registry[slug]
        try:
            persona = Persona.model_validate_json(
                config.persona_fixture.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError) as error:
            raise ValueError(
                f"invalid synthetic persona fixture for {slug!r}: {error}"
            ) from error
        if (persona.character_id, persona.display_name) != (
            config.character_id,
            config.display_name,
        ):
            raise ValueError(
                f"synthetic persona identity does not match {slug!r}"
            )

        try:
            response = config.agent_response_fixture.read_text(encoding="utf-8")
        except OSError as error:
            raise ValueError(
                f"invalid synthetic response fixture for {slug!r}: {error}"
            ) from error
        if not response.strip():
            raise ValueError(f"synthetic response fixture for {slug!r} is empty")

        participants.append(
            ConversationParticipant(
                persona=persona,
                provider=MockProvider(
                    {"agent_reply": config.agent_response_fixture}
                ),
                provider_name="mock",
                model_name="mock-round-robin",
            )
        )

    return participants


def _load_personas(
    character_slugs: Sequence[str],
    project_root: Path,
    provenance: list[PersonaSource] | None = None,
    captures: list[CapturedPersona] | None = None,
) -> list[Persona]:
    """Resolve and validate selected catalog personas before generation."""
    if isinstance(character_slugs, (str, bytes)) or not isinstance(
        character_slugs, Sequence
    ):
        raise ValueError("character_slugs must be a sequence of strings")
    if any(not isinstance(slug, str) for slug in character_slugs):
        raise ValueError("character_slugs must contain only strings")
    if len(character_slugs) < 2:
        raise ValueError("at least two characters are required")
    if len(character_slugs) != len(set(character_slugs)):
        raise ValueError("characters must not contain duplicates")

    registry = character_registry(project_root)
    unsupported = [slug for slug in character_slugs if slug not in registry]
    if unsupported:
        supported = ", ".join(registry)
        raise ValueError(
            f"unsupported character: {unsupported[0]!r}. Supported: {supported}"
        )

    personas: list[Persona] = []
    for slug in character_slugs:
        config = registry[slug]
        if config.live_persona_path is None:
            raise ValueError(f"live_persona_path is required for {slug!r}")
        try:
            raw = config.live_persona_path.read_bytes()
            persona = Persona.model_validate_json(raw)
        except (OSError, ValidationError) as error:
            raise ValueError(
                f"invalid live persona for {slug!r}: {error}"
            ) from error
        if (persona.character_id, persona.display_name) != (
            config.character_id,
            config.display_name,
        ):
            raise ValueError(f"persona identity does not match {slug!r}")
        personas.append(persona)
        if provenance is not None or captures is not None:
            try:
                source_path = config.live_persona_path.resolve().relative_to(project_root.resolve()).as_posix()
            except ValueError:
                source_path = str(config.live_persona_path.resolve())
            source_hash = hashlib.sha256(raw).hexdigest()
            if provenance is not None:
                provenance.append(PersonaSource(character_id=persona.character_id, path=source_path, sha256=source_hash))
            if captures is not None:
                captures.append(CapturedPersona(character_id=persona.character_id,
                    source={"path": source_path, "sha256": source_hash}, content=raw.decode("utf-8")))
    return personas


def _create_copilot_provider(model: str | None, **options: str) -> LLMProvider:
    return CopilotProvider(model=model, **options)


def run_conversation(
    *,
    character_slugs: Sequence[str],
    topic: str | None = None,
    scenario_id: str | None = None,
    information_mode: str | None = None,
    evidence_rotation: int = 0,
    turn_count: int,
    prompt_variant: str = "baseline_v1",
    trait_amplification: TraitAmplification = "off",
    provider: str = "mock",
    copilot_model: str | None = None,
    copilot_selection_mode: str | None = None,
    copilot_fusion_tier: str | None = None,
    output_language: Literal["en", "it"] = "en",
    speaker_selector: SpeakerSelector | None = None,
    seed: int = 42,
    output_root: Path = Path("outputs"),
    project_root: Path | None = None,
    run_id: str | None = None,
    timestamp: datetime | None = None,
    _save_run: _SaveConversationRun = save_conversation_run,
    _copilot_provider_factory: _CopilotProviderFactory = _create_copilot_provider,
    _translation_provider: LLMProvider | None = None,
) -> ConversationResult:
    """Run and atomically persist a mock or live Copilot conversation."""
    validate_prompt_variant(prompt_variant)
    validate_trait_amplification(trait_amplification)
    validate_output_language(output_language)
    if provider not in _SUPPORTED_PROVIDERS:
        supported = ", ".join(_SUPPORTED_PROVIDERS)
        raise ValueError(
            f"unsupported provider: {provider!r}. Supported: {supported}"
        )
    if trait_amplification != "off" and provider == "mock":
        raise AmplificationConfigurationError("Trait Amplification is incompatible with application mock synthetic Persona fixtures; use compatible Copilot Persona sources or set trait_amplification='off'")
    selection_config = ScenarioSelection(
        scenario_id=scenario_id, information_mode=information_mode, evidence_rotation=evidence_rotation,
    )
    resolved_project_root = _PROJECT_ROOT if project_root is None else Path(project_root)
    scenario, topic = resolve_scenario(
        selection_config, project_root=resolved_project_root,
        participant_count=len(character_slugs) if isinstance(character_slugs, Sequence) else 0, topic=topic,
    )
    if isinstance(turn_count, bool) or not isinstance(turn_count, int):
        raise ValueError("turn_count must be an integer")
    if provider == "copilot" and not (
        _MIN_LIVE_TURNS <= turn_count <= _MAX_LIVE_TURNS
    ):
        raise ValueError("copilot turn_count must be between 2 and 12")
    if provider == "mock" and turn_count <= 0:
        raise ValueError("turn_count must be greater than zero")
    if copilot_model is not None and (
        not isinstance(copilot_model, str) or not copilot_model.strip()
    ):
        raise ValueError("copilot_model must not be empty when provided")
    if provider == "mock" and copilot_model is not None:
        raise ValueError("copilot_model is only valid with provider='copilot'")
    if provider == "mock" and (copilot_selection_mode is not None or copilot_fusion_tier is not None):
        raise ValueError("Copilot selection options require provider='copilot'")
    selection = resolve_model_selection(
        copilot_model, selection_mode=copilot_selection_mode,
        fusion_tier=copilot_fusion_tier,
    )
    if run_id is not None:
        validate_run_id(run_id)

    provenance: list[PersonaSource] = []
    captures: list[CapturedPersona] = []
    profiles = ()
    if provider == "mock":
        participants = _load_mock_participants(
            character_slugs, resolved_project_root
        )
    else:
        try:
            personas = _load_personas(character_slugs, resolved_project_root, provenance,
                                      **({"captures": captures} if trait_amplification != "off" else {}))
        except (ValueError, OSError) as error:
            if trait_amplification == "off":
                raise
            raise AmplificationConfigurationError(
                "Unable to load compatible Persona inputs for Trait Amplification; check selected characters and Persona configuration, or choose Off"
            ) from error
        if trait_amplification != "off":
            profiles = resolve_behavioral_profiles(captures, project_root=resolved_project_root)
        fusion = selection is not None and selection.mode == "fusion"
        provider_options = ({"selection_mode": "fusion", "fusion_tier": selection.fusion_tier}
                            if fusion else {})
        participants = [
            ConversationParticipant(
                persona=persona,
                provider=_copilot_provider_factory("fusion" if fusion else copilot_model, **provider_options),
                provider_name="copilot",
                # A caller-selected model is declared configuration. Keeping
                # it on the participant preserves generate_reply()'s check
                # against provider-reported metadata. None leaves SDK-default
                # model identity absent until the provider reports it.
                model_name=None if fusion else copilot_model,
                model_selection=selection,
            )
            for persona in personas
        ]

    run = simulate_chat(
        participants=participants,
        prompt_variant=prompt_variant,
        **({"trait_amplification": trait_amplification, "behavioral_profiles": profiles,
            "persona_snapshots": captures} if trait_amplification != "off" else {}),
        speaker_selector=(
            RoundRobinSelector()
            if speaker_selector is None
            else speaker_selector
        ),
        topic=topic,
        turn_count=turn_count,
        seed=seed,
        run_id=run_id,
        timestamp=timestamp,
        **({"scenario": scenario,
            "allocation": cyclic_allocation(scenario, tuple(p.character_id for p in participants), rotation=evidence_rotation),
            "information_mode": selection_config.information_mode or "shared",
            "evidence_rotation": evidence_rotation} if scenario is not None else {}),
    )
    if provider == "copilot":
        run = ConversationRun.model_validate({**run.model_dump(), "persona_sources": provenance})
    artifact_directory = _save_run(output_root=Path(output_root), run=run)
    return _present_conversation(
        run=run, directory=artifact_directory, output_root=Path(output_root), output_language=output_language,
        provider=(_translation_provider if _translation_provider is not None
                  else participants[0].provider if provider == "copilot" else None),
    )


def run_mock_conversation(
    *,
    character_slugs: Sequence[str],
    topic: str | None = None,
    scenario_id: str | None = None,
    information_mode: str | None = None,
    evidence_rotation: int = 0,
    turn_count: int,
    prompt_variant: str = "baseline_v1",
    trait_amplification: TraitAmplification = "off",
    output_language: Literal["en", "it"] = "en",
    speaker_selector: SpeakerSelector | None = None,
    seed: int = 42,
    output_root: Path = Path("outputs"),
    project_root: Path | None = None,
    run_id: str | None = None,
    timestamp: datetime | None = None,
    _save_run: _SaveConversationRun = save_conversation_run,
    _translation_provider: LLMProvider | None = None,
) -> ConversationResult:
    """Run and persist one deterministic local mock conversation."""
    if isinstance(turn_count, bool) or not isinstance(turn_count, int):
        raise ValueError("turn_count must be a positive integer")
    return run_conversation(
        character_slugs=character_slugs, topic=topic, scenario_id=scenario_id,
        information_mode=information_mode, evidence_rotation=evidence_rotation,
        turn_count=turn_count, prompt_variant=prompt_variant, trait_amplification=trait_amplification, provider="mock",
        output_language=output_language, speaker_selector=speaker_selector, seed=seed,
        output_root=output_root, project_root=project_root, run_id=run_id,
        timestamp=timestamp, _save_run=_save_run, _translation_provider=_translation_provider,
    )
