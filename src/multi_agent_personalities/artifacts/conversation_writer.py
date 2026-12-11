"""Persistence for complete multi-agent conversation runs."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

from multi_agent_personalities.models.conversation import ConversationRun
from multi_agent_personalities.models.identifiers import validate_run_id


def scenario_transcript_metadata(run: ConversationRun) -> list[str]:
    """Safe display metadata only; never render the operator evidence snapshot."""
    provenance = run.scenario_provenance
    if provenance is None:
        return []
    return [
        f"**Scenario:** {provenance.scenario_snapshot.title}  ",
        f"**Scenario version:** {provenance.scenario_version}  ",
        f"**Information mode:** {provenance.information_mode}  ",
        f"**Evidence rotation:** {provenance.evidence_rotation}  ",
    ]


def amplification_transcript_metadata(run: ConversationRun) -> list[str]:
    """Only condition/version may leave the operator-only amplification record."""
    if run.amplification_provenance is None:
        return []
    return [
        f"**Trait Amplification:** {run.trait_amplification}  ",
        f"**Amplification mechanism:** {run.amplification_provenance.mechanism_version}  ",
    ]


def _render_transcript(run: ConversationRun) -> str:
    """Render a stable human-readable view without changing message content."""
    metadata = [
        "# Conversation Transcript",
        "",
        f"**Run ID:** {run.run_id}  ",
        f"**Topic:** {run.topic}  ",
        f"**Status:** {run.status}  ",
        f"**Provider:** {run.provider}  ",
    ]
    if run.model is not None:
        metadata.append(f"**Model:** {run.model}  ")
    if run.model_selection is not None:
        metadata.extend([
            f"**Selection mode:** {run.model_selection.mode}  ",
            f"**Requested model/routing:** {run.model_selection.requested_model}  ",
        ])
        if run.model_selection.fusion_tier is not None:
            metadata.append(f"**Fusion tier:** {run.model_selection.fusion_tier}  ")
        if run.model_selection.mode == "fixed":
            metadata.append("Fixed model requested; per-turn reported attribution is below.  ")
    else:
        metadata.append("**Selection policy:** not recorded / SDK default  ")
    if run.observed_models is not None:
        metadata.append(f"**Reported response models:** {', '.join(run.observed_models) or 'none'}  ")
        metadata.append(f"**Unattributed turns:** {run.unattributed_turn_count}  ")
    metadata.extend(
        [
            f"**Seed:** {run.seed}  ",
            f"**Created at:** {run.created_at.isoformat()}",
            "",
        ]
    )

    sections = metadata
    sections.extend(scenario_transcript_metadata(run))
    sections.extend(amplification_transcript_metadata(run))
    for message in run.messages:
        sections.extend(
            [
                f"## Turn {message.turn_index} — {message.speaker_name}",
                "",
            ]
        )
        generation = message.generation_metadata
        if (run.model_selection is not None and run.model_selection.mode == "fixed"
                and generation is not None and generation.model is None):
            sections.extend([
                f"**Configured compatibility label:** {message.model} (unverified)  ", "",
            ])
        reported = generation.model if generation is not None else None
        attribution = (generation.model_attribution or "historical attribution not recorded"
                       if generation is not None else "not recorded")
        sections.extend([
            f"**Reported response model:** {reported or 'unknown'} ({attribution})  ",
            "",
        ])
        if generation is not None and generation.response_model_label is not None:
            sections.extend([
                f"**Raw response model label:** {generation.response_model_label}  ",
                "",
            ])
        if generation is not None and generation.response_fusion is not None:
            routing = generation.response_fusion
            sections.extend([
                f"**Response Fusion labels:** source={routing.source_model or 'unknown'}; "
                f"synthetic={routing.synthetic_model or 'unknown'}; role={routing.role or 'unknown'}  ",
                "",
            ])
        if generation is not None and generation.usage_events:
            labels = []
            for event in generation.usage_events:
                label = event.model or "unknown"
                if event.response_model is not None:
                    label += f" (response_model={event.response_model})"
                if event.fusion is not None and event.fusion.source_model is not None:
                    label += f" (source_model={event.fusion.source_model})"
                labels.append(label)
            sections.extend([
                "**Usage-event models (ordered; may include auxiliary calls):** "
                + ", ".join(labels),
                "",
            ])
        if message.text:
            sections.extend([message.text, ""])
        else:
            sections.extend(
                [f"_Generation error: {message.error}_", ""]
            )

    return "\n".join(sections).rstrip("\n") + "\n"


def save_conversation_run(
    *,
    output_root: Path,
    run: ConversationRun,
) -> Path:
    """Atomically save a conversation without overwriting an existing run."""
    run_id = validate_run_id(run.run_id)
    runs_directory = Path(output_root) / "conversations" / "runs"
    runs_directory.mkdir(parents=True, exist_ok=True)
    run_directory = runs_directory / run_id
    lock_path = runs_directory / f".{run_id}.lock"
    lock_acquired = False
    temporary_directory: Path | None = None

    try:
        try:
            lock_fd = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            lock_acquired = True
        except FileExistsError as error:
            raise FileExistsError(
                f"conversation run is already reserved: {run_directory}"
            ) from error
        os.close(lock_fd)

        if run_directory.exists():
            raise FileExistsError(
                f"conversation run already exists: {run_directory}"
            )

        temporary_directory = Path(
            tempfile.mkdtemp(prefix=f".{run_id}.", dir=runs_directory)
        )
        (temporary_directory / "run.json").write_text(
            run.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )

        messages_jsonl = "".join(
            message.model_dump_json() + "\n" for message in run.messages
        )
        (temporary_directory / "messages.jsonl").write_text(
            messages_jsonl,
            encoding="utf-8",
        )

        (temporary_directory / "transcript.md").write_text(
            _render_transcript(run),
            encoding="utf-8",
        )

        # The lock prevents another repository writer from publishing the
        # same run ID while this atomic sibling rename is in progress.
        temporary_directory.rename(run_directory)
    except BaseException:
        if temporary_directory is not None:
            shutil.rmtree(temporary_directory, ignore_errors=True)
        raise
    finally:
        # Missing locks are harmless during cleanup. Other cleanup failures
        # are reported only when they would not mask an active failure.
        if lock_acquired:
            operation_failed = sys.exc_info()[0] is not None
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                if not operation_failed:
                    raise

    return run_directory
