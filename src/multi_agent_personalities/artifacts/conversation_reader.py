"""Read canonical artifacts without rewriting or inferring their provenance."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from multi_agent_personalities.models import ConversationRun, Message, validate_run_id


CANONICAL_FILES = ("run.json", "messages.jsonl", "transcript.md")


@dataclass(frozen=True)
class SavedConversation:
    run: ConversationRun
    directory: Path
    fingerprint: str


def load_saved_conversation(*, output_root: Path, run_id: str) -> SavedConversation:
    directory = Path(output_root) / "conversations" / "runs" / validate_run_id(run_id)
    raw = {name: (directory / name).read_bytes() for name in CANONICAL_FILES}
    run = ConversationRun.model_validate_json(raw["run.json"])
    messages = tuple(Message.model_validate_json(line)
                     for line in raw["messages.jsonl"].splitlines() if line.strip())
    if run.run_id != run_id or messages != run.messages:
        raise ValueError("canonical conversation artifacts are inconsistent")
    digest = sha256()
    for name in CANONICAL_FILES:
        encoded_name = name.encode("utf-8")
        digest.update(len(encoded_name).to_bytes(8, "big"))
        digest.update(encoded_name)
        digest.update(len(raw[name]).to_bytes(8, "big"))
        digest.update(raw[name])
    return SavedConversation(run=run, directory=directory, fingerprint=digest.hexdigest())
