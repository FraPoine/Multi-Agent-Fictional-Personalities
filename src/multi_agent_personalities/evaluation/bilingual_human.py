"""Persisted stratified assignments, blinded submissions and separate analysis."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

from multi_agent_personalities.evaluation.benchmark_human import CHARACTERS, RATER_ID, _append
from multi_agent_personalities.evaluation.bilingual_benchmark import BENCHMARK_ID, require_bilingual_review
from multi_agent_personalities.evaluation.persistence import _pilot_lock, _replace_text, load_jsonl


class Session(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    benchmark_id: Literal["three_personas_bilingual_short_v1"] = BENCHMARK_ID
    rater_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
    language: Literal["en", "it"]
    prior_exposure: StrictBool | None = None
    familiarity: dict[str, StrictInt] | None = None
    assigned_trial_ids: tuple[str, ...] = Field(min_length=6, max_length=6)
    candidate_order: dict[str, tuple[str, str, str]]
    presented_trial_ids: tuple[str, ...] = ()
    created_at: datetime
    screened_at: datetime | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.created_at.utcoffset() is None or (self.screened_at and self.screened_at.utcoffset() is None):
            raise ValueError("session timestamps must include an offset")
        if self.familiarity is None:
            if self.prior_exposure is not None or self.screened_at is not None or self.presented_trial_ids:
                raise ValueError("screening must precede trial exposure")
        elif (set(self.familiarity) != set(CHARACTERS) or any(not 0 <= value <= 3 for value in self.familiarity.values())
              or self.prior_exposure is None or self.screened_at is None):
            raise ValueError("screening requires all familiarity scores and previous-exposure status")
        return self


class Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    benchmark_id: Literal["three_personas_bilingual_short_v1"] = BENCHMARK_ID
    rater_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
    language: Literal["en", "it"]
    trial_id: str
    selected_character_id: str
    confidence: StrictInt = Field(ge=1, le=5)
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def offset(cls, value):
        if value.utcoffset() is None:
            raise ValueError("response timestamp must include an offset")
        return value


def assignment(answers, seed, rater_id):
    """Versioned SHA-256 seed; neither language nor previous exposure is an input."""
    digest = sha256(json.dumps([BENCHMARK_ID, seed, rater_id], separators=(",", ":")).encode()).digest()
    rng = random.Random(int.from_bytes(digest, "big"))
    selected = []
    for character in CHARACTERS:
        bucket = sorted(trial_id for trial_id, correct in answers.items() if correct == character)
        selected.extend(rng.sample(bucket, 2))
    rng.shuffle(selected)
    choices_rng = random.Random(int.from_bytes(sha256(digest + b"candidates").digest(), "big"))
    choices = {}
    for trial_id in selected:
        candidates = list(CHARACTERS)
        choices_rng.shuffle(candidates)
        choices[trial_id] = tuple(candidates)
    return tuple(selected), choices


def _state(directory, config, answers):
    sessions = load_jsonl(directory / "sessions.jsonl", Session)
    responses = load_jsonl(directory / "responses.jsonl", Response)
    by_rater = {session.rater_id: session for session in sessions}
    if len(by_rater) != len(sessions):
        raise ValueError("duplicate participant session")
    for session in sessions:
        ids, choices = assignment(answers, config.experiment_seed, session.rater_id)
        if session.assigned_trial_ids != ids or session.candidate_order != choices:
            raise ValueError("persisted assignment differs from the frozen sampling policy")
        presented = session.presented_trial_ids
        if presented != ids[:len(presented)] or len(presented) > 6:
            raise ValueError("presented trials differ from assigned order")
    grouped = {rater_id: [] for rater_id in by_rater}
    for response in responses:
        if response.rater_id not in by_rater:
            raise ValueError("response has no session")
        session = by_rater[response.rater_id]
        if (session.familiarity is None or response.language != session.language
                or response.selected_character_id not in CHARACTERS):
            raise ValueError("response differs from its session")
        grouped[response.rater_id].append(response)
    for rater_id, items in grouped.items():
        session = by_rater[rater_id]
        if (tuple(item.trial_id for item in items) != session.assigned_trial_ids[:len(items)]
                or len(items) > 6 or not len(items) <= len(session.presented_trial_ids) <= min(len(items) + 1, 6)):
            raise ValueError("responses must be a distinct prefix of presented assigned trials")
    return sessions, responses, grouped


def start_session(directory, rater_id, language):
    directory = Path(directory)
    if not RATER_ID.fullmatch(rater_id) or language not in ("en", "it"):
        raise ValueError("invalid participant identifier or language")
    with _pilot_lock(directory):
        _, config, _, answers = require_bilingual_review(directory)
        sessions, _, _ = _state(directory, config, answers)
        existing = next((session for session in sessions if session.rater_id == rater_id), None)
        if existing:
            if existing.language != language:
                raise ValueError("language is locked for this participant")
            return existing
        ids, choices = assignment(answers, config.experiment_seed, rater_id)
        session = Session(rater_id=rater_id, language=language, assigned_trial_ids=ids,
                          candidate_order=choices, created_at=datetime.now(timezone.utc))
        _append(directory, "sessions.jsonl", [*sessions, session])
        return session


def screen_participant(directory, rater_id, scores, prior_exposure, language=None):
    directory = Path(directory)
    with _pilot_lock(directory):
        _, config, _, answers = require_bilingual_review(directory)
        sessions, _, _ = _state(directory, config, answers)
        session = next((item for item in sessions if item.rater_id == rater_id), None)
        if session is None or session.familiarity is not None or (language is not None and language != session.language):
            raise ValueError("screening or language cannot be changed")
        updated = Session.model_validate({**session.model_dump(), "familiarity": scores,
                                         "prior_exposure": prior_exposure, "screened_at": datetime.now(timezone.utc)})
        _append(directory, "sessions.jsonl", [updated if item.rater_id == rater_id else item for item in sessions])
        return updated


def participant_view(directory, rater_id, *, language=None):
    """Return server-only state; persist presentation before rendering a trial."""
    directory = Path(directory)
    with _pilot_lock(directory):
        _, config, trials, answers = require_bilingual_review(directory)
        sessions, _, grouped = _state(directory, config, answers)
        session = next((item for item in sessions if item.rater_id == rater_id), None)
        if session is None:
            return None, None, 0
        if language is not None and language != session.language:
            raise ValueError("language is locked for this participant")
        count = len(grouped[rater_id])
        if session.familiarity is None or count == 6:
            return session, None, count
        trial_id = session.assigned_trial_ids[count]
        if trial_id not in session.presented_trial_ids:
            session = Session.model_validate({**session.model_dump(), "presented_trial_ids": (*session.presented_trial_ids, trial_id)})
            _append(directory, "sessions.jsonl", [session if item.rater_id == rater_id else item for item in sessions])
        return session, next(trial for trial in trials[session.language] if trial.trial_id == trial_id), count


def submit_short_response(directory, rater_id, trial_id, selected, confidence, *, language=None):
    directory = Path(directory)
    with _pilot_lock(directory):
        _, config, _, answers = require_bilingual_review(directory)
        sessions, responses, grouped = _state(directory, config, answers)
        session = next((item for item in sessions if item.rater_id == rater_id), None)
        if session is None or session.familiarity is None or (language is not None and language != session.language):
            raise ValueError("complete screening and retain the selected language")
        count = len(grouped[rater_id])
        if (count == 6 or trial_id != session.assigned_trial_ids[count]
                or trial_id not in session.presented_trial_ids or selected not in CHARACTERS):
            raise ValueError("submit only the next presented unanswered trial")
        response = Response(rater_id=rater_id, language=session.language, trial_id=trial_id,
                            selected_character_id=selected, confidence=confidence, timestamp=datetime.now(timezone.utc))
        _append(directory, "responses.jsonl", [*responses, response])
        return response


LIMITATIONS = (
    "Exploratory descriptive development benchmark; chance baseline is 1/3. Six trials provide limited individual "
    "measurement precision, and participants can receive different subsets. Language is self-selected, not randomized; "
    "language-group differences cannot establish a causal language effect. Prior quiz exposure can create recognition or "
    "memory bias. Translation can alter recognizability despite structural checks and manual review. The original batch "
    "requested a fixed model on a Fusion-only account; historical metadata does not establish controlled model selection. "
    "Repeated raters and shared source conversations are dependent observations. New results must not be pooled with "
    "historical ratings as one unchanged experiment. Presentation counts record server delivery attempts, not verified reading."
)


def analyze_bilingual_benchmark(directory):
    directory = Path(directory)
    with _pilot_lock(directory):
        _, config, _, answers = require_bilingual_review(directory)
        sessions, responses, grouped = _state(directory, config, answers)
        by_rater = {session.rater_id: session for session in sessions}
        completed = {rater_id for rater_id, items in grouped.items() if len(items) == 6}
        eligible = {session.rater_id for session in sessions if session.rater_id in completed
                    and min(session.familiarity.values()) >= config.familiarity_threshold}
        primary = {rater_id for rater_id in eligible if by_rater[rater_id].prior_exposure is False}
        exposed = {rater_id for rater_id in eligible if by_rater[rater_id].prior_exposure is True}

        def metric(items):
            correct = sum(item.selected_character_id == answers[item.trial_id] for item in items)
            return {"responses": len(items), "correct": correct, "accuracy": correct / len(items) if items else None}

        def mean(items):
            return sum(item.confidence for item in items) / len(items) if items else None

        def language_metrics(items):
            return {language: metric([item for item in items if item.language == language]) for language in ("en", "it")}

        matrices = {language: {true: {selected: 0 for selected in CHARACTERS} for true in CHARACTERS} for language in ("en", "it")}
        for item in responses:
            matrices[item.language][answers[item.trial_id]][item.selected_character_id] += 1
        report = {
            "benchmark_id": BENCHMARK_ID, "chance_baseline": 1 / 3, "trials_per_participant": 6,
            "sessions": len(sessions), "completed_sessions": len(completed), "incomplete_sessions": len(sessions) - len(completed),
            "eligible_complete_sessions": len(eligible), "overall": metric(responses), "by_language": language_metrics(responses),
            "primary_unexposed_familiar_complete": metric([item for item in responses if item.rater_id in primary]),
            "primary_by_language": language_metrics([item for item in responses if item.rater_id in primary]),
            "previously_exposed_familiar_complete": metric([item for item in responses if item.rater_id in exposed]),
            "exposed_by_language": language_metrics([item for item in responses if item.rater_id in exposed]),
            "by_character_and_language": {language: {character: metric([item for item in responses if item.language == language
                and answers[item.trial_id] == character]) for character in CHARACTERS} for language in ("en", "it")},
            "confusion_matrices": matrices,
            "confidence_by_language": {language: {
                "correct": mean([item for item in responses if item.language == language and item.selected_character_id == answers[item.trial_id]]),
                "incorrect": mean([item for item in responses if item.language == language and item.selected_character_id != answers[item.trial_id]]),
            } for language in ("en", "it")},
            "per_participant": {session.rater_id: {**metric(grouped[session.rater_id]), "language": session.language,
                "prior_exposure": session.prior_exposure, "completed": session.rater_id in completed,
                "eligible_complete": session.rater_id in eligible} for session in sessions},
            "familiarity_distribution": {language: {character: {str(score): sum(session.language == language
                and session.familiarity is not None and session.familiarity[character] == score for session in sessions)
                for score in range(4)} for character in CHARACTERS} for language in ("en", "it")},
            "trial_exposure_counts": {trial_id: {language: {
                "assigned": sum(session.language == language and trial_id in session.assigned_trial_ids for session in sessions),
                "presented": sum(session.language == language and trial_id in session.presented_trial_ids for session in sessions),
                "answered": sum(item.language == language and item.trial_id == trial_id for item in responses),
            } for language in ("en", "it")} for trial_id in answers},
            "previous_exposure_groups": {label: {
                "sessions": sum(session.prior_exposure is value for session in sessions),
                "completed": sum(session.prior_exposure is value and session.rater_id in completed for session in sessions),
                **metric([item for item in responses if by_rater[item.rater_id].prior_exposure is value]),
            } for label, value in (("unexposed", False), ("previously_exposed", True), ("unknown", None))},
            "limitations": LIMITATIONS,
        }
        _replace_text(directory / "analysis.json", json.dumps(report, indent=2) + "\n")
        _replace_text(directory / "report.md", "# Short bilingual development benchmark\n\n" +
                      "\n\n".join(f"## {key}\n\n```json\n{json.dumps(value, indent=2, ensure_ascii=False)}\n```" for key, value in report.items()) + "\n")
    return report
