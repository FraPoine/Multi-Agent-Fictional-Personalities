"""Derive and manually approve a short bilingual benchmark without new conversations."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator
import yaml

from multi_agent_personalities.application.translation_service import _unique_object
from multi_agent_personalities.evaluation.benchmark import ALIASES, METADATA, PublicBenchmarkTrial, _UniqueLoader, _load_run
from multi_agent_personalities.evaluation.benchmark_human import (
    CHARACTERS, RATER_ID, REVIEW_FILES, _validate_review_artifacts, require_review,
)
from multi_agent_personalities.evaluation.persistence import _pilot_lock, _replace_text, load_jsonl
from multi_agent_personalities.llm.base import LLMProvider
from multi_agent_personalities.llm.copilot_provider import CopilotProvider
from multi_agent_personalities.models import GenerationMetadata, ModelSelection


BENCHMARK_ID = "three_personas_bilingual_short_v1"
ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = ROOT / "configs/benchmark_three_personas_bilingual_short_v1.yaml"
PROMPT_PATH = ROOT / "prompts/translation/recognition_trials_it_v1.md"
FUSION_STANDARD = ModelSelection(mode="fusion", requested_model="fusion", fusion_tier="standard")
TRANSLATION_FILES = ("trials_it.jsonl", "translation.json", "review.md", "leakage_checks.json")
PACKAGE_FILES = ("benchmark_manifest.json", "trials_en.jsonl", "answer_key.jsonl", "trial_provenance.json", "source_approval.json")
FRENCH = ("mon ami", "mes amis", "mon cher", "vite", "voilà", "eh bien", "mais oui", "mon dieu")
PLACEHOLDERS = re.compile(r"\[[^\]\n]*\]")
PRIVATE_LABELS = re.compile(r"\b(?:correct_character_id|source_run_id|source_message_id|scenario_id|persona_path|speaker_character_id)\b", re.I)


class BilingualConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    benchmark_id: Literal["three_personas_bilingual_short_v1"]
    source_benchmark_id: Literal["three_personas_v1"]
    experiment_seed: StrictInt = Field(ge=0)
    trials_per_participant: Literal[6]
    trials_per_character: Literal[2]
    familiarity_threshold: Literal[2]
    translation_provider: Literal["copilot"]
    translation_selection: ModelSelection

    @model_validator(mode="after")
    def fusion_standard(self):
        if self.translation_selection != FUSION_STANDARD:
            raise ValueError("trial translation requires explicit Copilot Fusion Standard")
        return self


class TranslatedTrial(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    trial_id: str = Field(pattern=r"^trial_[0-9a-f]{32}$")
    display_text: StrictStr = Field(min_length=1)


class TrialTranslations(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    trials: tuple[TranslatedTrial, ...] = Field(min_length=18, max_length=18)


class TranslationRecord(TrialTranslations):
    benchmark_id: Literal["three_personas_bilingual_short_v1"]
    source_english_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_language: Literal["en"]
    target_language: Literal["it"]
    prompt_version: Literal["recognition_trials_it_v1"]
    prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    generation_metadata: GenerationMetadata


def _json(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_object)


def _hashes(directory, files):
    return {name: sha256((Path(directory) / name).read_bytes()).hexdigest() for name in files}


def _jsonl(records):
    return "".join(record.model_dump_json() + "\n" for record in records)


def _source_snapshot(directory, output_root):
    """Strict read-only checks: never acquire a lock or write in the original set."""
    directory, output_root = Path(directory), Path(output_root)
    require_review(directory)
    _validate_review_artifacts(directory)
    manifest = _json(directory / "benchmark_manifest.json")
    sources = {}
    for source in manifest["sources"].values():
        run, hashes = _load_run(output_root / "conversations/runs" / source["run_id"], source["run_id"])
        if hashes != source["sha256"]:
            raise ValueError("original source fingerprints no longer match approval")
        sources[run.run_id] = run
    answers = [json.loads(line) for line in (directory / "answer_key.jsonl").read_text().splitlines() if line.strip()]
    for answer in answers:
        messages = {message.message_id: message for message in sources[answer["source_run_id"]].messages}
        message = messages.get(answer["source_message_id"])
        if (message is None or message.text != answer["original_text"]
                or message.turn_index != answer["turn_index"] or message.speaker_character_id != answer["correct_character_id"]):
            raise ValueError("original answer provenance does not match its source")
    return manifest, answers, _hashes(directory, (*REVIEW_FILES, "review_approval.json"))


def prepare_bilingual_benchmark(*, source_directory: Path, output_root: Path,
                                source_output_root: Path | None = None, config_path: Path = CONFIG_PATH) -> Path:
    source_directory = Path(source_directory).resolve()
    source_output_root = Path(source_output_root).resolve() if source_output_root else source_directory.parents[2]
    config = BilingualConfig.model_validate(yaml.load(Path(config_path).read_text(), Loader=_UniqueLoader)["benchmark"])
    original, answers, source_hashes = _source_snapshot(source_directory, source_output_root)
    public = load_jsonl(source_directory / "trials_public.jsonl", PublicBenchmarkTrial)
    manifest = {
        "benchmark_id": BENCHMARK_ID, "status": "development_pilot", "trial_count": 18,
        "config": config.model_dump(), "config_sha256": sha256(Path(config_path).read_bytes()).hexdigest(),
        "source_directory": str(source_directory), "source_output_root": str(source_output_root),
        "source_hashes": source_hashes, "source_runs": original["sources"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    provenance = [{"trial_id": trial.trial_id, "source_trial_id": trial.trial_id,
                   "source_benchmark_id": "three_personas_v1", "source_display_sha256": sha256(trial.display_text.encode()).hexdigest()}
                  for trial in public]
    key = [{"trial_id": answer["trial_id"], "correct_character_id": answer["correct_character_id"],
            "source_trial_id": answer["trial_id"]} for answer in answers]
    parent = Path(output_root) / "evaluation/benchmarks"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / BENCHMARK_ID
    lock = parent / f".{BENCHMARK_ID}.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    temporary = None
    try:
        os.close(descriptor)
        if target.exists():
            raise FileExistsError("bilingual benchmark already exists")
        temporary = Path(tempfile.mkdtemp(prefix=f".{BENCHMARK_ID}.", dir=parent))
        (temporary / "trials_en.jsonl").write_bytes((source_directory / "trials_public.jsonl").read_bytes())
        (temporary / "source_approval.json").write_bytes((source_directory / "review_approval.json").read_bytes())
        for name, value in (("benchmark_manifest.json", manifest), ("trial_provenance.json", provenance)):
            (temporary / name).write_text(json.dumps(value, indent=2) + "\n")
        (temporary / "answer_key.jsonl").write_text("".join(json.dumps(item) + "\n" for item in key))
        (temporary / "sessions.jsonl").write_text("")
        (temporary / "responses.jsonl").write_text("")
        if _source_snapshot(source_directory, source_output_root)[2] != source_hashes:
            raise ValueError("original benchmark changed during preparation")
        temporary.rename(target)
    finally:
        if temporary is not None and temporary.exists():
            shutil.rmtree(temporary)
        lock.unlink(missing_ok=True)
    return target


def load_prepared(directory):
    directory = Path(directory)
    manifest = _json(directory / "benchmark_manifest.json")
    config = BilingualConfig.model_validate(manifest["config"])
    if manifest["benchmark_id"] != BENCHMARK_ID or manifest["trial_count"] != 18:
        raise ValueError("invalid bilingual benchmark manifest")
    original, source_answers, source_hashes = _source_snapshot(manifest["source_directory"], manifest["source_output_root"])
    if source_hashes != manifest["source_hashes"] or original["sources"] != manifest["source_runs"]:
        raise ValueError("original approved source changed")
    if sha256((directory / "trials_en.jsonl").read_bytes()).hexdigest() != source_hashes["trials_public.jsonl"]:
        raise ValueError("English trials differ from the approved original")
    if sha256((directory / "source_approval.json").read_bytes()).hexdigest() != source_hashes["review_approval.json"]:
        raise ValueError("original approval snapshot differs")
    trials = load_jsonl(directory / "trials_en.jsonl", PublicBenchmarkTrial)
    answers = [json.loads(line) for line in (directory / "answer_key.jsonl").read_text().splitlines() if line.strip()]
    expected = [{"trial_id": a["trial_id"], "correct_character_id": a["correct_character_id"], "source_trial_id": a["trial_id"]} for a in source_answers]
    if answers != expected:
        raise ValueError("derived answer key differs from the original")
    provenance = [{"trial_id": trial.trial_id, "source_trial_id": trial.trial_id, "source_benchmark_id": "three_personas_v1",
                   "source_display_sha256": sha256(trial.display_text.encode()).hexdigest()} for trial in trials]
    if _json(directory / "trial_provenance.json") != provenance:
        raise ValueError("trial provenance differs from approved English trials")
    return manifest, config, trials, {answer["trial_id"]: answer["correct_character_id"] for answer in answers}


def validate_translations(payload, english):
    if tuple(trial.trial_id for trial in payload.trials) != tuple(trial.trial_id for trial in english):
        raise ValueError("translations must match all 18 trial IDs in exact order")
    for source, target in zip(english, payload.trials, strict=True):
        text = unicodedata.normalize("NFKC", target.display_text)
        if not text.strip() or PLACEHOLDERS.findall(text) != PLACEHOLDERS.findall(source.display_text):
            raise ValueError("translation changed anonymization placeholders or is empty")
        if (ALIASES.search(text.replace("_", " ")) or re.search(r"\bercole\b", text, re.I)
                or METADATA.search(text) or PRIVATE_LABELS.search(text)):
            raise ValueError("translation contains an identity or private-metadata leak")
        for phrase in FRENCH:
            pattern = r"\b" + re.escape(phrase) + r"\b"
            if len(re.findall(pattern, source.display_text, re.I)) != len(re.findall(pattern, text, re.I)):
                raise ValueError("translation changed meaningful French expressions")


def _render_pairs(english, italian):
    lines = ["# Bilingual manual review — inspect every pair", "",
             "Check fidelity, tone, French expressions, placeholders, and added identity clues. Automated checks are not semantic validation.", ""]
    for en, it in zip(english, italian, strict=True):
        lines += [f"## {en.trial_id}", "", "### English (approved)", "", en.display_text, "", "### Italiano", "", it.display_text, ""]
    return "\n".join(lines) + "\n"


def validate_translation_artifacts(directory, english):
    directory = Path(directory)
    record = TranslationRecord.model_validate(_json(directory / "translation/translation.json"))
    if (record.source_english_sha256 != sha256((directory / "trials_en.jsonl").read_bytes()).hexdigest()
            or record.prompt_sha256 != sha256(PROMPT_PATH.read_bytes()).hexdigest()
            or record.generation_metadata.provider != "copilot" or record.generation_metadata.model_selection != FUSION_STANDARD
            or record.created_at.utcoffset() is None):
        raise ValueError("translation provenance differs from the requested Fusion policy or source")
    validate_translations(record, english)
    italian = load_jsonl(directory / "translation/trials_it.jsonl", PublicBenchmarkTrial)
    expected = [PublicBenchmarkTrial(trial_id=it.trial_id, display_text=it.display_text, candidate_character_ids=en.candidate_character_ids)
                for en, it in zip(english, record.trials, strict=True)]
    if italian != expected or (directory / "translation/review.md").read_text() != _render_pairs(english, italian):
        raise ValueError("translation public texts or review pairs are inconsistent")
    checks = {"all_trials_checked": [trial.trial_id for trial in english], "identity_and_placeholder_checks": "passed", "manual_review_required": True}
    if _json(directory / "translation/leakage_checks.json") != checks:
        raise ValueError("translation leakage-check artifact is inconsistent")
    return italian


def translate_bilingual_benchmark(directory, *, provider: LLMProvider | None = None):
    directory = Path(directory)
    with _pilot_lock(directory):
        manifest, config, english, _ = load_prepared(directory)
        target = directory / "translation"
        if target.exists():
            validate_translation_artifacts(directory, english)
            return target
        if (directory / "review_approval.json").exists():
            raise ValueError("cannot translate an already approved benchmark")
        raw_prompt = PROMPT_PATH.read_bytes()
        template = raw_prompt.decode()
        if template.count("{public_trials_json}") != 1:
            raise ValueError("invalid translation template")
        public_payload = {"trials": [{"trial_id": t.trial_id, "display_text": t.display_text} for t in english]}
        prompt = template.replace("{public_trials_json}", json.dumps(public_payload, ensure_ascii=False))
        selected = provider if provider is not None else CopilotProvider(selection_mode="fusion", fusion_tier="standard")
        result = selected.generate(prompt, task_name="benchmark_trial_translation")
        if result.metadata.provider != "copilot" or result.metadata.model_selection != config.translation_selection:
            raise ValueError("translation requires explicit Copilot Fusion Standard metadata")
        payload = TrialTranslations.model_validate(json.loads(result.text, object_pairs_hook=_unique_object))
        validate_translations(payload, english)
        record = TranslationRecord(**payload.model_dump(), benchmark_id=BENCHMARK_ID,
            source_english_sha256=sha256((directory / "trials_en.jsonl").read_bytes()).hexdigest(),
            source_language="en", target_language="it", prompt_version="recognition_trials_it_v1",
            prompt_sha256=sha256(raw_prompt).hexdigest(), created_at=datetime.now(timezone.utc), generation_metadata=result.metadata)
        italian = [PublicBenchmarkTrial(trial_id=it.trial_id, display_text=it.display_text, candidate_character_ids=en.candidate_character_ids)
                   for en, it in zip(english, payload.trials, strict=True)]
        temporary = Path(tempfile.mkdtemp(prefix=".translation.", dir=directory))
        try:
            (temporary / "trials_it.jsonl").write_text(_jsonl(italian))
            (temporary / "translation.json").write_text(record.model_dump_json(indent=2) + "\n")
            (temporary / "review.md").write_text(_render_pairs(english, italian))
            (temporary / "leakage_checks.json").write_text(json.dumps({
                "all_trials_checked": [t.trial_id for t in english], "identity_and_placeholder_checks": "passed", "manual_review_required": True,
            }, indent=2) + "\n")
            if load_prepared(directory)[0] != manifest:
                raise ValueError("benchmark changed during translation")
            temporary.rename(target)
        finally:
            if temporary.exists(): shutil.rmtree(temporary)
    return target


def _review_hashes(directory):
    return _hashes(directory, (*PACKAGE_FILES, *(f"translation/{name}" for name in TRANSLATION_FILES)))


def approve_bilingual_review(directory, reviewer, reviewed_trial_ids):
    directory = Path(directory)
    if not RATER_ID.fullmatch(reviewer):
        raise ValueError("invalid reviewer identifier")
    with _pilot_lock(directory):
        _, _, english, _ = load_prepared(directory)
        validate_translation_artifacts(directory, english)
        if len(reviewed_trial_ids) != 18 or set(reviewed_trial_ids) != {trial.trial_id for trial in english}:
            raise ValueError("manual review must cover all 18 bilingual pairs")
        if (directory / "review_approval.json").exists():
            raise ValueError("bilingual benchmark is already approved")
        if any((directory / filename).read_text().strip() for filename in ("sessions.jsonl", "responses.jsonl")):
            raise ValueError("cannot approve after collection begins")
        approval = {"benchmark_id": BENCHMARK_ID, "status": "approved", "reviewer_id": reviewer,
                    "timestamp": datetime.now(timezone.utc).isoformat(), "reviewed_trial_ids": list(reviewed_trial_ids),
                    "sha256": _review_hashes(directory)}
        _replace_text(directory / "review_approval.json", json.dumps(approval, indent=2) + "\n")
    return approval


def require_bilingual_review(directory):
    directory = Path(directory)
    manifest, config, english, answers = load_prepared(directory)
    italian = validate_translation_artifacts(directory, english)
    approval = _json(directory / "review_approval.json")
    if (approval.get("status") != "approved" or approval.get("benchmark_id") != BENCHMARK_ID
            or approval.get("sha256") != _review_hashes(directory)
            or len(approval.get("reviewed_trial_ids", [])) != 18
            or set(approval["reviewed_trial_ids"]) != {trial.trial_id for trial in english}
            or not RATER_ID.fullmatch(approval.get("reviewer_id", ""))):
        raise ValueError("bilingual benchmark requires valid manual approval of all 18 pairs")
    return manifest, config, {"en": english, "it": italian}, answers
