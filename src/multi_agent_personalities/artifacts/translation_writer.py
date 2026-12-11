"""Atomic publication of derived translations in a separately reserved slot."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
import tempfile

from multi_agent_personalities.models import ConversationRun
from multi_agent_personalities.models.translation import ConversationTranslation
from multi_agent_personalities.artifacts.conversation_writer import scenario_transcript_metadata, amplification_transcript_metadata


def render_translation(translation: ConversationTranslation, run: ConversationRun) -> str:
    sections = [
        "# Italian conversation translation", "",
        "Derived from the canonical English conversation. Structural validation does not establish semantic fidelity.", "",
        f"**Source run ID:** {translation.source_run_id}  ",
        f"**Topic:** {translation.topic}  ",
        f"**Source fingerprint:** {translation.source_artifact_sha256}  ",
        f"**Translation prompt:** {translation.prompt_version} ({translation.prompt_sha256})  ",
        f"**Created at:** {translation.created_at.isoformat()}  ",
        f"**Translation provider:** {translation.generation_metadata.provider}  ",
        f"**Reported translation model:** {translation.generation_metadata.model or 'unknown'}", "",
    ]
    sections.extend(scenario_transcript_metadata(run))
    sections.extend(amplification_transcript_metadata(run))
    for source, translated in zip(run.messages, translation.messages, strict=True):
        sections.extend([
            f"## Turn {source.turn_index} — {source.speaker_name}", "",
            f"**Original message ID:** {translated.message_id}", "", translated.text, "",
        ])
    return "\n".join(sections).rstrip("\n") + "\n"


@contextmanager
def reserve_translation(run_directory: Path):
    """Hold the reservation across reuse checking, generation and publication."""
    parent = run_directory / "translations"
    parent.mkdir(exist_ok=True)
    lock = parent / ".it.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(descriptor)
        yield parent / "it"
    finally:
        failed = sys.exc_info()[0] is not None
        try:
            lock.unlink(missing_ok=True)
        except OSError:
            if not failed:
                raise


def publish_translation(*, directory: Path, translation: ConversationTranslation, run: ConversationRun) -> None:
    """Caller holds the translation reservation. Never replace an existing slot."""
    if directory.exists():
        raise FileExistsError("Italian translation already exists")
    temporary = Path(tempfile.mkdtemp(prefix=".it.", dir=directory.parent))
    try:
        (temporary / "translation.json").write_text(translation.model_dump_json(indent=2) + "\n", encoding="utf-8")
        (temporary / "transcript.md").write_text(render_translation(translation, run), encoding="utf-8")
        if directory.exists():
            raise FileExistsError("Italian translation already exists")
        temporary.rename(directory)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
