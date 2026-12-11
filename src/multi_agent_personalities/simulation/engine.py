"""Selector-driven conversation simulation engine."""

from dataclasses import replace
from datetime import datetime, timezone
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Sequence
from uuid import uuid4

from multi_agent_personalities.prompt_variants import (
    PROMPT_DIRECTORY, PROMPT_SOURCES,
    prompt_template_sha256,
    validate_prompt_variant,
)

from multi_agent_personalities.models.conversation import ConversationRun, PersonaSource
from multi_agent_personalities.models.behavioral_profile import BehavioralProfile, BehavioralProfileCatalog
from multi_agent_personalities.models.behavioral_run import CapturedPersona, BehavioralProfileBinding, AmplificationProvenance
from multi_agent_personalities.behavioral_prompt_sources import (
    TraitAmplification, validate_trait_amplification, BEHAVIORAL_AMPLIFICATION_VERSION,
    amplification_template_name, behavioral_profile_sha256,
)
from multi_agent_personalities.models.scenario import Scenario, InformationAllocation
from multi_agent_personalities.models.scenario_run import (
    ScenarioProvenance, PromptSource, scenario_sha256, source_sha256,
)
from multi_agent_personalities.scenario_execution import ScenarioSelection, scenario_topic
from multi_agent_personalities.scenario_information import cyclic_allocation, validate_allocation, project_information
from multi_agent_personalities.scenario_prompt_sources import (
    SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION, _sources,
)
from multi_agent_personalities.models.identifiers import validate_run_id
from multi_agent_personalities.models.message import Message
from multi_agent_personalities.simulation.participant import (
    ConversationParticipant,
    generate_participant_reply,
)
from multi_agent_personalities.simulation.reply_generation import (
    TurnReplyGenerator,
)
from multi_agent_personalities.simulation.speaker_selector import (
    SpeakerSelector,
    select_valid_speaker,
)


def _require_non_empty(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must not be empty")


def simulate_chat(
    *,
    participants: Sequence[ConversationParticipant],
    speaker_selector: SpeakerSelector,
    topic: str,
    turn_count: int,
    seed: int,
    run_id: str | None = None,
    timestamp: datetime | None = None,
    turn_reply_generator: TurnReplyGenerator | None = None,
    prompt_variant: str = "baseline_v1",
    scenario: Scenario | None = None,
    allocation: InformationAllocation | None = None,
    information_mode: str | None = None,
    evidence_rotation: int = 0,
    trait_amplification: TraitAmplification = "off",
    behavioral_profiles: Sequence[BehavioralProfile] = (),
    persona_snapshots: Sequence[CapturedPersona] = (),
) -> ConversationRun:
    """Generate a complete conversation using an injected speaker selector.

    ``created_at`` marks the run start. Every message receives the same
    timestamp in this deterministic mock implementation; provider-specific
    timing can be introduced later without clock calls inside the turn loop.
    """
    validate_prompt_variant(prompt_variant)
    validate_trait_amplification(trait_amplification)
    amplified = trait_amplification != "off"
    if not amplified and (behavioral_profiles or persona_snapshots):
        raise ValueError("behavioral profiles and Persona snapshots require amplification to be enabled")
    using_standard_reply_generator = (
        turn_reply_generator is None
        or turn_reply_generator is generate_participant_reply
    )
    if not using_standard_reply_generator and prompt_variant != "baseline_v1":
        raise ValueError("prompt variants require the standard reply generator")
    if amplified and not using_standard_reply_generator:
        raise ValueError("amplification requires the standard reply generator")
    if scenario is not None and not using_standard_reply_generator:
        raise ValueError("scenario context requires the standard reply generator")
    if scenario is None and allocation is not None:
        raise ValueError("allocation requires a scenario")
    selection = ScenarioSelection(
        scenario_id=scenario.scenario_id if scenario is not None else None,
        information_mode=information_mode, evidence_rotation=evidence_rotation,
    )
    template_hash = (
        prompt_template_sha256(prompt_variant)
        if using_standard_reply_generator
        else None
    )
    if len(participants) < 2:
        raise ValueError("at least two participants are required")
    participant_ids = tuple(
        participant.character_id for participant in participants
    )
    if len(participant_ids) != len(set(participant_ids)):
        raise ValueError("participants must have unique character_id values")
    bindings = ()
    if amplified:
        if (not isinstance(behavioral_profiles, Sequence) or not behavioral_profiles
                or any(not isinstance(p, BehavioralProfile) for p in behavioral_profiles)):
            raise ValueError("amplification requires one validated behavioral profile per participant")
        BehavioralProfileCatalog(profiles=tuple(behavioral_profiles))
        if (not isinstance(persona_snapshots, Sequence)
                or any(not isinstance(p, CapturedPersona) for p in persona_snapshots)):
            raise ValueError("amplification requires captured Persona inputs")
        profiles_by_id = {p.character_id: p for p in behavioral_profiles}
        captures_by_id = {p.character_id: p for p in persona_snapshots}
        if (set(profiles_by_id) != set(participant_ids) or set(captures_by_id) != set(participant_ids)
                or len(persona_snapshots) != len(participant_ids)):
            raise ValueError("amplification requires exactly one matching profile and Persona snapshot per participant")
        bindings = tuple(BehavioralProfileBinding(
            character_id=identity, profile_snapshot=profiles_by_id[identity],
            profile_content_sha256=behavioral_profile_sha256(profiles_by_id[identity]),
            persona_snapshot=captures_by_id[identity],
        ) for identity in participant_ids)
        captured_participants = []
        for participant, binding in zip(participants, bindings):
            captured_persona = binding.persona_snapshot.persona()
            if captured_persona != participant.persona:
                raise ValueError("runtime Persona must match the exact captured Persona input")
            captured_participants.append(replace(participant, persona=captured_persona))
        participants = tuple(captured_participants)
    participant_by_id = {
        participant.character_id: participant for participant in participants
    }
    _require_non_empty(topic, "topic")
    if turn_count <= 0:
        raise ValueError("turn_count must be greater than zero")
    if run_id is not None:
        validate_run_id(run_id)

    provider_names = {participant.provider_name for participant in participants}
    if len(provider_names) != 1:
        raise ValueError("participants must use one uniform provider_name")
    model_names = {participant.model_name for participant in participants}
    if len(model_names) != 1:
        raise ValueError("participants must use one uniform model_name")
    provider_name = participants[0].provider_name
    model_name = participants[0].model_name
    selections = {participant.model_selection for participant in participants}
    if len(selections) != 1:
        raise ValueError("participants must use one uniform model selection policy")
    model_selection = participants[0].model_selection
    fusion = model_selection is not None and model_selection.mode == "fusion"

    created_at = timestamp or datetime.now(timezone.utc)
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    resolved_run_id = validate_run_id(run_id or uuid4().hex)
    using_custom_reply_generator = turn_reply_generator is not None
    reply_generator = (
        partial(generate_participant_reply, prompt_variant=prompt_variant)
        if using_standard_reply_generator
        else turn_reply_generator
    )

    scenario_provenance = None
    amplification_provenance = None
    captured_sources = ()
    if scenario is not None:
        if topic != scenario_topic(scenario):
            raise ValueError("scenario topic must contain only the trusted public fields")
        if allocation is None:
            allocation = cyclic_allocation(scenario, participant_ids, rotation=evidence_rotation)
        validate_allocation(scenario, allocation)
        if allocation.participant_ids != participant_ids:
            raise ValueError("allocation must match engine participant order")
        if allocation != cyclic_allocation(scenario, participant_ids, rotation=evidence_rotation):
            raise ValueError("allocation must match the declared evidence rotation")
    if scenario is not None or amplified:
        dialogue_names = PROMPT_SOURCES[prompt_variant]
        scenario_names = _sources(SCENARIO_CONTEXT_VERSION, SCENARIO_POLICY_VERSION) if scenario is not None else ()
        amplification_names = (amplification_template_name(BEHAVIORAL_AMPLIFICATION_VERSION),) if amplified else ()
        names = dialogue_names + scenario_names + amplification_names
        captured_sources = tuple(PromptSource(path=name, content=(PROMPT_DIRECTORY / name).read_bytes().decode("utf-8"))
                                 for name in names)
        count = len(dialogue_names)
        template_hash = source_sha256(captured_sources[:count])
        if scenario is not None:
            scenario_sources = captured_sources[:count + len(scenario_names)]
            scenario_provenance = ScenarioProvenance(
                scenario_id=scenario.scenario_id, scenario_version=scenario.version,
                scenario_content_sha256=scenario_sha256(scenario), scenario_snapshot=scenario,
                information_mode=selection.information_mode or "shared", evidence_rotation=evidence_rotation,
                participant_ids=participant_ids, allocation=allocation,
                scenario_context_sha256=source_sha256(scenario_sources[count:]),
                prompt_sources=scenario_sources,
            )
        if amplified:
            amplification_provenance = AmplificationProvenance(
                bindings=bindings, prompt_sources=captured_sources[:count] + captured_sources[-1:],
                amplification_template_sha256=source_sha256(captured_sources[-1:]),
            )

    # Scenario and amplified runs render exclusively from captured sources. Files
    # edited during generation cannot silently change prompts or their hashes.
    with (TemporaryDirectory(prefix="scenario-prompts-") if captured_sources else nullcontext(None)) as temporary:
        directory = Path(temporary) if temporary is not None else None
        if captured_sources:
            for source in captured_sources:
                path = directory / source.path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.content.encode("utf-8"))
        history: list[Message] = []
        generated_message_ids: set[str] = set()
        for turn_index in range(turn_count):
            selected_character_id = select_valid_speaker(
                speaker_selector,
                participant_ids=participant_ids,
                history=tuple(history),
                turn_index=turn_index,
            )
            participant = participant_by_id[selected_character_id]
            generated_message = reply_generator(
                participant=participant,
                history=tuple(history),
                topic=topic,
                run_id=resolved_run_id,
                turn_index=turn_index,
                timestamp=created_at,
                **({
                    "scenario_context": project_information(
                        scenario, allocation, participant_id=selected_character_id,
                        information_mode=scenario_provenance.information_mode,
                    ),
                } if scenario_provenance is not None else {}),
                **({"_prompt_directory": directory} if directory is not None else {}),
                **({"behavioral_profile": profiles_by_id[selected_character_id]} if amplified else {}),
            )
            if not isinstance(generated_message, Message):
                raise ValueError("turn reply generator must return a Message")
            if using_custom_reply_generator:
                generated_message = Message.model_validate(
                    generated_message.model_dump(mode="python")
                )
            if generated_message.run_id != resolved_run_id:
                raise ValueError("generated message run_id must match the current run")
            if generated_message.turn_index != turn_index:
                raise ValueError(
                    "generated message turn_index must match the current turn"
                )
            if generated_message.speaker_character_id != selected_character_id:
                raise ValueError(
                    "generated message speaker must match the selected participant"
                )
            if generated_message.speaker_name != participant.display_name:
                raise ValueError(
                    "generated message speaker_name must match the selected participant"
                )
            if generated_message.provider != participant.provider_name:
                raise ValueError(
                    "generated message provider must match the selected participant"
                )
            metadata = generated_message.generation_metadata
            if fusion and (metadata is None or metadata.model_selection != model_selection
                           or generated_message.model != metadata.model):
                raise ValueError("generated Fusion message must match the selection policy and attribution")
            if metadata is not None and metadata.model_selection is not None:
                if model_selection is not None and metadata.model_selection != model_selection:
                    raise ValueError("generated message selection policy must match the participant")
                if not fusion and metadata.model_selection.mode == "fusion":
                    raise ValueError("Fusion generation requires explicit participant selection")
            if (
                participant.model_name is not None
                and generated_message.model != participant.model_name
            ):
                raise ValueError(
                    "generated message model must match the selected participant"
                )
            if generated_message.message_id in generated_message_ids:
                raise ValueError("generated message_id values must be unique")
            generated_message_ids.add(generated_message.message_id)
            history.append(generated_message)

        message_providers = {message.provider for message in history}
        if len(message_providers) != 1:
            raise ValueError("generated messages must use one uniform provider")
        effective_provider = history[0].provider
        if effective_provider != provider_name:
            raise ValueError(
                "generated message provider must match the declared provider"
            )

        message_models = {message.model for message in history}
        if not fusion and len(message_models) != 1:
            raise ValueError("generated messages must use one uniform model")
        effective_model = history[0].model if len(message_models) == 1 else None
        if model_name is not None and effective_model != model_name:
            raise ValueError(
                "generated message model must match the declared model"
            )
        observed_models = tuple(dict.fromkeys(
            message.generation_metadata.model for message in history
            if message.generation_metadata is not None and message.generation_metadata.model is not None
        ))
        unattributed_turn_count = sum(
            message.generation_metadata is None or message.generation_metadata.model is None
            for message in history
        )
        if model_selection is not None:
            effective_model = (observed_models[0]
                               if len(observed_models) == 1 and not unattributed_turn_count else None)

        return ConversationRun(
            run_id=resolved_run_id,
            topic=topic,
            character_ids=participant_ids,
            turn_count=turn_count,
            seed=seed,
            provider=effective_provider,
            model=effective_model,
            created_at=created_at,
            status="completed",
            prompt_variant=prompt_variant if template_hash is not None else None,
            prompt_template_sha256=template_hash,
            messages=tuple(history),
            model_selection=model_selection,
            configured_model=model_selection.requested_model if model_selection else None,
            observed_models=observed_models,
            unattributed_turn_count=unattributed_turn_count,
            **({"scenario_provenance": scenario_provenance} if scenario_provenance is not None else {}),
            **({"amplification_provenance": amplification_provenance,
                "persona_sources": tuple(PersonaSource(character_id=b.character_id,
                    path=b.persona_snapshot.source.path, sha256=b.persona_snapshot.source.sha256)
                    for b in bindings)} if amplified else {}),
        )
