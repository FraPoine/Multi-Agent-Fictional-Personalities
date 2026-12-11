"""FastAPI delivery layer for conversations and investigations."""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup

from multi_agent_personalities.models.model_selection import resolve_model_selection
from multi_agent_personalities.case_catalog import (
    CaseCatalog,
    default_case_catalog_directory,
    load_case_catalog,
)
from multi_agent_personalities.prompt_variants import PROMPT_SOURCES
from multi_agent_personalities.behavioral_prompt_sources import validate_trait_amplification
from multi_agent_personalities.behavioral_profiles import EXPERIMENTAL_CHARACTER_IDS
from multi_agent_personalities.application.behavioral_selection import AmplificationConfigurationError
from multi_agent_personalities.scenario_information import load_scenarios
from multi_agent_personalities.scenario_execution import ScenarioSelection, resolve_scenario
from multi_agent_personalities.application import (
    ConversationResult,
    run_conversation,
)
from multi_agent_personalities.models import Message
from multi_agent_personalities.models.translation import validate_output_language
from multi_agent_personalities.artifacts.conversation_reader import load_saved_conversation
from multi_agent_personalities.application.translation_service import load_existing_translation
from multi_agent_personalities.pipeline import CharacterConfig, character_registry
from multi_agent_personalities.web.investigation_routes import (
    create_investigation_router,
)
from multi_agent_personalities.web.investigation_store import (
    InMemoryInvestigationRegistry,
)
from multi_agent_personalities.case_content_catalog import CaseContentCatalog, default_case_content_directory, load_case_content_catalog
from multi_agent_personalities.conclusion_catalog import PublicConclusionCatalog, default_public_conclusion_directory, load_public_conclusion_catalog
from multi_agent_personalities.resource_text_catalog import ResourceTextCatalog, default_resource_text_directory, load_resource_text_catalog


WEB_DIRECTORY = Path(__file__).resolve().parent
PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_ROOT = PROJECT_ROOT / "outputs"
TEMPLATE_DIRECTORY = WEB_DIRECTORY / "templates"
STATIC_DIRECTORY = WEB_DIRECTORY / "static"
templates = Jinja2Templates(directory=TEMPLATE_DIRECTORY)
logger = logging.getLogger(__name__)
_PALETTE_SIZE = 4
_SUPPORTED_CONVERSATION_PROVIDERS = ("mock", "copilot")
DEFAULT_CONVERSATION_TOPIC = "A valuable document disappeared from a locked room."
_MAX_MODEL_LENGTH = 100
# Allow only paragraphs, emphasis and breaks. HTML, links and images stay text.
_MESSAGE_MARKDOWN = MarkdownIt("zero", {"html": False, "breaks": True}).enable(
    ["emphasis", "newline", "escape"]
)
_ARTIFACT_DESCRIPTIONS = {
    "run.json": "Operator-only metadata and messages; scenario runs include the complete initial evidence allocation.",
    "messages.jsonl": "One serialized message per line.",
    "transcript.md": "Human-readable Markdown transcript.",
}


@dataclass(frozen=True)
class CharacterPresentation:
    """Catalog-derived character data used only by the conversation UI."""

    slug: str
    character_id: str
    display_name: str
    description: str
    initials: str
    presentation_class: str
    selected: bool


@dataclass(frozen=True)
class MessagePresentation:
    """One message paired with identity-independent visual metadata."""

    message: Message
    initials: str
    presentation_class: str
    body_html: Markup


def _display_initials(display_name: str) -> str:
    """Return deterministic initials from the first and last name words."""

    words = display_name.split()
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][0].upper()
    return (words[0][0] + words[-1][0]).upper()


def _character_presentations(
    registry: Mapping[str, CharacterConfig],
    selected_characters: Sequence[str],
) -> tuple[CharacterPresentation, ...]:
    selected = set(selected_characters)
    return tuple(
        CharacterPresentation(
            slug=config.slug,
            character_id=config.character_id,
            display_name=config.display_name,
            description=config.description,
            initials=_display_initials(config.display_name),
            presentation_class=f"participant-tone-{index % _PALETTE_SIZE + 1}",
            selected=config.slug in selected,
        )
        for index, config in enumerate(registry.values())
    )


def _message_presentations(
    messages: Sequence[Message],
    characters: Sequence[CharacterPresentation],
    translated_texts: Mapping[str, str] | None = None,
) -> tuple[MessagePresentation, ...]:
    presentation_by_id = {
        character.character_id: character for character in characters
    }
    presented: list[MessagePresentation] = []
    for message in messages:
        character = presentation_by_id.get(message.speaker_character_id)
        presented.append(
            MessagePresentation(
                message=message,
                # Only the restricted parser's escaped output is trusted HTML.
                body_html=Markup(_MESSAGE_MARKDOWN.render(
                    translated_texts[message.message_id] if translated_texts is not None else message.text
                )),
                initials=(
                    character.initials
                    if character is not None
                    else _display_initials(message.speaker_name)
                ),
                presentation_class=(
                    character.presentation_class
                    if character is not None
                    else "participant-tone-neutral"
                ),
            )
        )
    return tuple(presented)


def _repository_relative_path(path: Path, display_root: Path) -> str:
    """Format a trusted application-service path for local display."""
    return path.relative_to(display_root).as_posix()


def _validate_conversation_form(
    *,
    characters: list[str] | None,
    topic: str | None,
    turn_count: str | None,
    provider: str | None,
    copilot_model: str | None,
    supported_characters: Sequence[str],
) -> tuple[
    list[str], str, int | None, str, str | None, dict[str, str], str, str, str
]:
    """Validate form values and retain safe display values for re-rendering."""
    submitted_characters = list(characters or [])
    supported = set(supported_characters)
    selected_characters = [
        character for character in submitted_characters if character in supported
    ]
    raw_topic = topic or ""
    normalized_topic = raw_topic.strip() or DEFAULT_CONVERSATION_TOPIC
    raw_turn_count = turn_count or ""
    raw_provider = provider or "mock"
    normalized_provider = raw_provider.strip().lower()
    raw_copilot_model = copilot_model or ""
    normalized_copilot_model = raw_copilot_model.strip() or None
    field_errors: dict[str, str] = {}

    if len(submitted_characters) != len(set(submitted_characters)):
        field_errors["characters"] = "Select each available character only once."
    elif any(character not in supported for character in submitted_characters):
        field_errors["characters"] = "Select only currently available characters."
    elif len(submitted_characters) < 2:
        field_errors["characters"] = "Select at least two characters."

    parsed_turn_count: int | None = None
    normalized_turn_count = raw_turn_count.strip()
    if normalized_turn_count.isascii() and normalized_turn_count.isdecimal():
        try:
            parsed_turn_count = int(normalized_turn_count)
        except ValueError:
            pass
    if parsed_turn_count is None or not 2 <= parsed_turn_count <= 12:
        field_errors["turn_count"] = (
            "Enter a whole number between 2 and 12."
        )

    if normalized_provider not in _SUPPORTED_CONVERSATION_PROVIDERS:
        field_errors["provider"] = "Select Mock or Copilot."

    if normalized_copilot_model is not None and (
        len(normalized_copilot_model) > _MAX_MODEL_LENGTH
        or not normalized_copilot_model.isprintable()
    ):
        field_errors["copilot_model"] = (
            "Enter a model identifier of at most 100 printable characters."
        )
    elif (
        normalized_provider != "copilot"
        and normalized_copilot_model is not None
    ):
        field_errors["copilot_model"] = (
            "A Copilot model can only be set when Copilot is selected."
        )

    return (
        selected_characters,
        normalized_topic,
        parsed_turn_count,
        normalized_provider,
        normalized_copilot_model,
        field_errors,
        raw_topic,
        raw_turn_count,
        raw_copilot_model,
    )


def _page_context(
    *,
    registry: Mapping[str, CharacterConfig],
    display_root: Path,
    selected_characters: Sequence[str] | None = None,
    topic: str = DEFAULT_CONVERSATION_TOPIC,
    turn_count: int | str = 6,
    provider: str = "mock",
    copilot_model: str = "",
    copilot_selection_mode: str = "",
    copilot_fusion_tier: str = "",
    prompt_variant: str = "baseline_v1",
    trait_amplification: str = "off",
    output_language: str = "en",
    conversation_result: ConversationResult | None = None,
    scenario_choices: Sequence[dict[str, object]] = (),
    scenario_id: str = "",
    information_mode: str = "",
    evidence_rotation: int | str = 0,
    field_errors: Mapping[str, str] | None = None,
    error_message: str | None = None,
) -> dict[str, object]:
    """Build the shared template context for conversation pages."""
    resolved_selection = (
        tuple(registry) if selected_characters is None else selected_characters
    )
    available_characters = _character_presentations(
        registry,
        resolved_selection,
    )
    run_id: str | None = None
    artifact_directory_path: str | None = None
    artifact_files: tuple[dict[str, str], ...] = ()
    displayed_language = "en"
    displayed_topic = topic
    translated_texts = None
    if conversation_result is not None:
        run_id = conversation_result.run_id
        artifact_directory_path = _repository_relative_path(
            conversation_result.artifact_directory,
            display_root,
        )
        artifact_files = tuple(
            {
                "filename": artifact_path.name,
                "description": _ARTIFACT_DESCRIPTIONS[artifact_path.name],
                "path": _repository_relative_path(artifact_path, display_root),
            }
            for artifact_path in conversation_result.artifact_paths
        )
        displayed_topic = conversation_result.run.topic
        if conversation_result.translation is not None:
            translated = conversation_result.translation
            artifact_files += tuple({
                "filename": f"translations/it/{filename}",
                "description": "Derived Italian translation, separate from canonical English artifacts.",
                "path": _repository_relative_path(translated.artifact_directory / filename, display_root),
            } for filename in ("translation.json", "transcript.md"))
            if conversation_result.output_language == "it":
                displayed_language = "it"
                displayed_topic = translated.translation.topic
                translated_texts = {message.message_id: message.text for message in translated.translation.messages}

    if conversation_result is not None:
        trait_amplification = conversation_result.run.trait_amplification
    scenario_metadata = None
    if conversation_result is not None and conversation_result.run.scenario_provenance is not None:
        provenance = conversation_result.run.scenario_provenance
        scenario_id = provenance.scenario_id
        information_mode = provenance.information_mode
        evidence_rotation = provenance.evidence_rotation
        topic = ""
        scenario_metadata = {
            "title": provenance.scenario_snapshot.title,
            "version": provenance.scenario_version,
            "background": provenance.scenario_snapshot.public_background,
            "information_mode": information_mode, "evidence_rotation": evidence_rotation,
        }
    return {
        "scenario_choices": scenario_choices,
        "scenario_id_value": scenario_id,
        "information_mode_value": information_mode,
        "evidence_rotation_value": evidence_rotation,
        "scenario_metadata": scenario_metadata,
        "page_title": "Multi-Agent Fictional Personalities",
        "provider_name": (
            conversation_result.run.provider
            if conversation_result is not None
            else provider
        ),
        "provider_value": provider,
        "copilot_model_value": copilot_model,
        "copilot_selection_mode_value": copilot_selection_mode,
        "copilot_fusion_tier_value": copilot_fusion_tier,
        "prompt_variant_value": prompt_variant,
        "trait_amplification_value": trait_amplification,
        "output_language_value": output_language,
        "displayed_language": displayed_language,
        "displayed_topic": displayed_topic,
        "prompt_variants": tuple(PROMPT_SOURCES),
        "available_characters": available_characters,
        "topic_value": topic,
        "turn_count_value": turn_count,
        "conversation_result": conversation_result,
        "message_presentations": (
            _message_presentations(
                conversation_result.run.messages,
                available_characters,
                translated_texts,
            )
            if conversation_result is not None
            else ()
        ),
        "run_id": run_id,
        "artifact_directory_path": artifact_directory_path,
        "artifact_files": artifact_files,
        "field_errors": dict(field_errors or {}),
        "error_message": error_message,
    }


def _render_page(
    request: Request,
    *,
    registry: Mapping[str, CharacterConfig],
    display_root: Path,
    status_code: int = 200,
    **context_values: object,
) -> HTMLResponse:
    """Render the shared interface with an explicit response status."""
    scenario_values = dict(getattr(request.state, "scenario_values", {}))
    scenario_values.update(context_values)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=_page_context(
            registry=registry,
            display_root=display_root,
            scenario_choices=request.app.state.conversation_scenario_choices,
            **scenario_values,
        ),
        status_code=status_code,
    )


def create_app(
    *,
    project_root: Path | None = None,
    output_root: Path | None = None,
    investigation_registry: InMemoryInvestigationRegistry | None = None,
    case_catalog: CaseCatalog | None = None,
    case_content_catalog: CaseContentCatalog | None = None,
    public_conclusion_catalog: PublicConclusionCatalog | None = None,
    resource_text_catalog: ResourceTextCatalog | None = None,
    include_compatibility_cases: bool = False,
    include_deferred_cases: bool = False,
) -> FastAPI:
    """Create the local web application without starting a server."""
    resolved_project_root = (
        PROJECT_ROOT if project_root is None else Path(project_root)
    )
    resolved_output_root = (
        OUTPUT_ROOT if output_root is None else Path(output_root)
    )
    registry = character_registry(resolved_project_root)
    resolved_case_catalog = (
        load_case_catalog(default_case_catalog_directory(resolved_project_root))
        if case_catalog is None
        else case_catalog
    )
    case_ids = {case.case_id for case in resolved_case_catalog.cases}
    content_directory = default_case_content_directory(resolved_project_root)
    public_directory = default_public_conclusion_directory(resolved_project_root)
    discovered_content = case_content_catalog or (
        load_case_content_catalog(content_directory)
        if content_directory.is_dir() else CaseContentCatalog(cases=())
    )
    discovered_public = public_conclusion_catalog or (
        load_public_conclusion_catalog(public_directory)
        if public_directory.is_dir() else PublicConclusionCatalog(cases=())
    )
    content_ids = {case.case_id for case in discovered_content.cases}
    public_ids = {case.case_id for case in discovered_public.cases}
    if not content_ids & case_ids and case_catalog is not None and case_content_catalog is None:
        discovered_content = CaseContentCatalog(cases=())
        content_ids = set()
    if not public_ids & case_ids and case_catalog is not None and public_conclusion_catalog is None:
        discovered_public = PublicConclusionCatalog(cases=())
        public_ids = set()
    if not content_ids <= case_ids:
        raise ValueError("case and content catalogues have incompatible case IDs")
    if not public_ids <= case_ids or public_ids != content_ids:
        raise ValueError("case, content, and public-conclusion catalogues have incompatible case IDs")
    resolved_case_content_catalog = discovered_content
    resolved_public_conclusion_catalog = discovered_public
    resource_text_directory = default_resource_text_directory(resolved_project_root)
    configured_resource_case_ids = (
        {path.name for path in resource_text_directory.iterdir() if path.is_dir()}
        if resource_text_directory.is_dir() else set()
    )
    if resource_text_catalog is not None:
        resolved_resource_text_catalog = resource_text_catalog
    elif case_catalog is not None and not configured_resource_case_ids & case_ids:
        resolved_resource_text_catalog = ResourceTextCatalog(resources=())
    else:
        resolved_resource_text_catalog = (
            load_resource_text_catalog(resource_text_directory, resolved_case_catalog)
            if resource_text_directory.is_dir() else ResourceTextCatalog(resources=())
        )
    resource_case_ids = {resource.case_id for resource in resolved_resource_text_catalog.resources}
    if not resource_case_ids <= case_ids:
        raise ValueError("case and resource-text catalogues have incompatible case IDs")
    resolved_investigation_registry = (
        InMemoryInvestigationRegistry(case_catalog=resolved_case_catalog, case_content_catalog=resolved_case_content_catalog, public_conclusion_catalog=resolved_public_conclusion_catalog, resource_text_catalog=resolved_resource_text_catalog)
        if investigation_registry is None
        else investigation_registry
    )
    if investigation_registry is not None:
        resolved_investigation_registry.configure_catalogues(
            case_catalog=resolved_case_catalog,
            case_content_catalog=resolved_case_content_catalog,
            public_conclusion_catalog=resolved_public_conclusion_catalog,
            resource_text_catalog=resolved_resource_text_catalog,
        )
    supported_characters = tuple(registry)
    display_root = resolved_output_root.parent
    application = FastAPI(
        title="Multi-Agent Fictional Personalities",
        description=(
            "Conversation interface for fictional detective agents."
        ),
        version="0.1.0",
    )
    application.state.conversation_scenario_choices = tuple(
        {"scenario_id": s.scenario_id, "title": s.title, "version": s.version,
         "public_background": s.public_background}
        for s in load_scenarios(resolved_project_root / "configs/conversation/scenarios/public")
    )
    application.state.investigation_registry = resolved_investigation_registry
    application.state.case_catalog = resolved_case_catalog
    application.state.case_content_catalog = resolved_case_content_catalog
    application.state.public_conclusion_catalog = resolved_public_conclusion_catalog
    application.state.resource_text_catalog = resolved_resource_text_catalog
    @application.get("/static/{path:path}", name="static")
    async def static_asset(path: str) -> Response:
        """Serve the fixed local assets without a worker-thread hop."""
        media_types = {
            "styles.css": "text/css",
            "conversation.js": "text/javascript",
            "investigation.js": "text/javascript",
        }
        if path not in media_types:
            return Response(status_code=404)
        return Response(
            content=(STATIC_DIRECTORY / path).read_bytes(),
            media_type=media_types[path],
        )

    @application.get("/case-assets/{path:path}", name="case_asset")
    async def case_asset(path: str) -> Response:
        base = default_case_catalog_directory(resolved_project_root).parent.resolve()
        candidate = (base / path).resolve()
        if base not in candidate.parents or not candidate.is_file():
            return Response(status_code=404)
        media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}.get(candidate.suffix.lower())
        if media is None: return Response(status_code=404)
        return Response(content=candidate.read_bytes(), media_type=media)

    @application.get("/", response_class=HTMLResponse)
    async def home(request: Request) -> HTMLResponse:
        """Render the static conversation workspace."""
        return _render_page(
            request,
            registry=registry,
            display_root=display_root,
        )

    @application.get("/conversations/{run_id}", response_class=HTMLResponse, name="view_conversation")
    async def view_conversation(request: Request, run_id: str, output_language: str = "en") -> HTMLResponse:
        """View persisted languages without generation, translation or writes."""
        try:
            validate_output_language(output_language)
            source = load_saved_conversation(output_root=resolved_output_root, run_id=run_id)
        except FileNotFoundError:
            return HTMLResponse("Saved English conversation not found.", status_code=404)
        except (ValueError, OSError):
            return HTMLResponse("Invalid language, run identifier, or canonical artifacts.", status_code=400)
        translation = None
        failure = None
        try:
            translation = load_existing_translation(source)
        except (ValueError, OSError):
            failure = "Italian translation is invalid or stale. The original English conversation is shown."
        if output_language == "it" and translation is None and failure is None:
            failure = "Italian translation is not available. The original English conversation is shown."
        result = ConversationResult(
            run=source.run, artifact_directory=source.directory, output_language=output_language,
            translation=translation, translation_error=failure,
        )
        selection = source.run.model_selection
        return _render_page(
            request, registry=registry, display_root=display_root,
            status_code=409 if output_language == "it" and failure else 200,
            selected_characters=[slug for slug, config in registry.items() if config.character_id in source.run.character_ids],
            topic=source.run.topic, turn_count=source.run.turn_count, provider=source.run.provider,
            copilot_model=selection.requested_model if selection is not None and selection.mode == "fixed" else "",
            copilot_selection_mode=selection.mode if selection else "",
            copilot_fusion_tier=selection.fusion_tier or "" if selection else "",
            prompt_variant=source.run.prompt_variant or "baseline_v1", output_language=output_language,
            conversation_result=result,
        )

    @application.post(
        "/conversations",
        response_class=HTMLResponse,
        name="start_conversation",
    )
    async def start_conversation(
        request: Request,
        characters: Annotated[list[str] | None, Form()] = None,
        topic: Annotated[str | None, Form()] = None,
        turn_count: Annotated[str | None, Form()] = None,
        provider: Annotated[str | None, Form()] = None,
        copilot_model: Annotated[str | None, Form()] = None,
        copilot_selection_mode: Annotated[str | None, Form()] = None,
        copilot_fusion_tier: Annotated[str | None, Form()] = None,
        prompt_variant: Annotated[str, Form()] = "baseline_v1",
        trait_amplification: Annotated[str, Form()] = "off",
        output_language: Annotated[str, Form()] = "en",
        scenario_id: Annotated[str | None, Form()] = None,
        information_mode: Annotated[str | None, Form()] = None,
        evidence_rotation: Annotated[str, Form()] = "0",
    ) -> HTMLResponse:
        """Run and persist a provider-backed conversation off the event loop."""
        (
            selected_characters,
            normalized_topic,
            parsed_turn_count,
            normalized_provider,
            normalized_copilot_model,
            field_errors,
            topic_value,
            turn_count_value,
            copilot_model_value,
        ) = _validate_conversation_form(
            characters=characters,
            topic=topic,
            turn_count=turn_count,
            provider=provider,
            copilot_model=copilot_model,
            supported_characters=supported_characters,
        )
        scenario_id = scenario_id or None
        information_mode = information_mode or None
        request.state.scenario_values = {
            "scenario_id": scenario_id or "", "information_mode": information_mode or "",
            "evidence_rotation": evidence_rotation, "trait_amplification": trait_amplification,
        }
        parsed_rotation = 0
        try:
            if not evidence_rotation.isascii() or not evidence_rotation.isdecimal():
                raise ValueError("rotation must be a non-negative integer")
            parsed_rotation = int(evidence_rotation)
            scenario_selection = ScenarioSelection(
                scenario_id=scenario_id, information_mode=information_mode,
                evidence_rotation=parsed_rotation,
            )
            # Resolve identifiers server-side. No file paths or private evidence
            # are accepted from the browser, and invalid forms never generate.
            resolve_scenario(
                scenario_selection, project_root=resolved_project_root,
                participant_count=len(selected_characters),
                topic=(topic if topic and topic.strip() else None) if scenario_id else normalized_topic,
            )
        except (ValueError, OSError):
            field_errors["scenario"] = (
                "Select an available scenario with exactly three characters, no topic override, "
                "and a non-negative whole-number rotation. Information mode and rotation require a scenario."
            )
        try:
            validate_trait_amplification(trait_amplification)
            if trait_amplification != "off":
                if normalized_provider != "copilot":
                    raise ValueError("Behavioral V1 requires compatible Copilot Personas; synthetic Mock Personas are incompatible. Select Copilot or Off.")
                if any(registry[slug].character_id not in EXPERIMENTAL_CHARACTER_IDS for slug in selected_characters if slug in registry):
                    raise ValueError("Behavioral V1 supports Holmes, Poirot and Layton. Remove unsupported characters or select Off.")
        except ValueError as error:
            field_errors["trait_amplification"] = str(error)
        if prompt_variant not in PROMPT_SOURCES:
            field_errors["prompt_variant"] = "Select baseline_v1, dialogue_v2, or dialogue_v3."
        try:
            validate_output_language(output_language)
        except ValueError:
            field_errors["output_language"] = "Select English or Italian. Scenario/topic input must remain English."
        selection_mode = (copilot_selection_mode or "").strip() or None
        fusion_tier = (copilot_fusion_tier or "").strip() or None
        try:
            if normalized_provider != "copilot" and (selection_mode or fusion_tier):
                raise ValueError("Copilot selection options require the Copilot provider.")
            resolve_model_selection(normalized_copilot_model, selection_mode=selection_mode, fusion_tier=fusion_tier)
        except ValueError:
            field_errors["copilot_selection_mode"] = (
                "Choose SDK default, Fixed with a model identifier, or Fusion with no fixed model "
                "and a Standard, High, or Max tier. Copilot options require the Copilot provider."
            )
        if field_errors:
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=400,
                selected_characters=selected_characters,
                topic=topic_value,
                turn_count=turn_count_value,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                field_errors=field_errors,
                error_message=(
                    "Please correct the highlighted fields and submit again."
                ),
            )

        if parsed_turn_count is None:
            raise RuntimeError("validated turn count is unexpectedly missing")

        try:
            result = await asyncio.to_thread(
                partial(
                    run_conversation,
                    character_slugs=selected_characters,
                    topic=None if scenario_id else normalized_topic,
                    **({"scenario_id": scenario_id, "information_mode": information_mode,
                        "evidence_rotation": parsed_rotation}
                       if scenario_id is not None or information_mode is not None or parsed_rotation != 0 else {}),
                    turn_count=parsed_turn_count,
                    provider=normalized_provider,
                    copilot_model=normalized_copilot_model,
                    **({"copilot_selection_mode": selection_mode, "copilot_fusion_tier": fusion_tier}
                       if selection_mode is not None or fusion_tier is not None else {}),
                    prompt_variant=prompt_variant,
                    **({"trait_amplification": trait_amplification} if trait_amplification != "off" else {}),
                    output_language=output_language,
                    seed=42,
                    output_root=resolved_output_root,
                    project_root=resolved_project_root,
                ),
            )
        except AmplificationConfigurationError as error:
            logger.warning("Trait Amplification configuration rejected", exc_info=True)
            return _render_page(
                request, registry=registry, display_root=display_root, status_code=400,
                selected_characters=selected_characters, topic=topic_value,
                turn_count=turn_count_value, provider=normalized_provider,
                copilot_model=copilot_model_value, prompt_variant=prompt_variant,
                copilot_selection_mode=selection_mode or "", copilot_fusion_tier=fusion_tier or "",
                output_language=output_language, field_errors={"trait_amplification": str(error)},
                error_message="Check the Trait Amplification configuration and submit again.",
            )
        except FileExistsError:
            logger.exception("Conversation run identifier collision")
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=409,
                selected_characters=selected_characters,
                topic=normalized_topic,
                turn_count=parsed_turn_count,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                error_message=(
                    "A run with the generated identifier already exists. "
                    "Submit the conversation again."
                ),
            )
        except TimeoutError:
            logger.exception("Conversation provider timed out")
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=504,
                selected_characters=selected_characters,
                topic=normalized_topic,
                turn_count=parsed_turn_count,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                error_message=(
                    "Copilot did not finish in time. Check your connection and "
                    "GitHub Copilot access, then try again."
                    if normalized_provider == "copilot"
                    else "The conversation did not finish in time. Try again."
                ),
            )
        except OSError:
            logger.exception("Conversation persistence failed")
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=500,
                selected_characters=selected_characters,
                topic=normalized_topic,
                turn_count=parsed_turn_count,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                error_message=(
                    "The conversation could not be saved. Check that the "
                    "outputs directory is writable and try again."
                    if normalized_provider == "mock"
                    else (
                        "The Copilot conversation could not be completed or "
                        "saved. Check GitHub Copilot access and confirm that the "
                        "outputs directory is writable, then try again."
                    )
                ),
            )
        except ValueError:
            logger.exception("Conversation generation validation failed")
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=500,
                selected_characters=selected_characters,
                topic=normalized_topic,
                turn_count=parsed_turn_count,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                error_message=(
                    "The local mock conversation could not be generated. "
                    "Check the project fixtures and try again."
                    if normalized_provider == "mock"
                    else (
                        "The Copilot conversation could not be generated with "
                        "the selected model. Check the configuration and try "
                        "again."
                    )
                ),
            )
        except Exception:
            if normalized_provider != "copilot":
                raise
            logger.exception("Conversation provider failed")
            return _render_page(
                request,
                registry=registry,
                display_root=display_root,
                status_code=502,
                selected_characters=selected_characters,
                topic=normalized_topic,
                turn_count=parsed_turn_count,
                provider=normalized_provider,
                copilot_model=copilot_model_value,
                copilot_selection_mode=selection_mode or "",
                copilot_fusion_tier=fusion_tier or "",
                prompt_variant=prompt_variant,
                output_language=output_language,
                error_message=(
                    "Copilot could not start or complete the conversation. "
                    "Confirm that GitHub CLI authentication and Copilot access "
                    "are available, then try again."
                ),
            )

        return _render_page(
            request,
            registry=registry,
            display_root=display_root,
            selected_characters=selected_characters,
            topic=normalized_topic,
            turn_count=parsed_turn_count,
            provider=normalized_provider,
            copilot_model=copilot_model_value,
            copilot_selection_mode=selection_mode or "",
            copilot_fusion_tier=fusion_tier or "",
            prompt_variant=prompt_variant,
            output_language=output_language,
            conversation_result=result,
            status_code=502 if result.translation_error else 200,
        )

    @application.get("/health")
    async def health() -> dict[str, str]:
        """Report local application availability without external calls."""
        return {"status": "ok", "provider": "mock"}

    application.include_router(
        create_investigation_router(
            registry=resolved_investigation_registry,
            project_root=resolved_project_root,
            catalogue=registry,
            case_catalog=resolved_case_catalog,
            templates=templates,
            include_compatibility_cases=include_compatibility_cases,
            include_deferred_cases=include_deferred_cases,
        )
    )

    return application


app = create_app()
