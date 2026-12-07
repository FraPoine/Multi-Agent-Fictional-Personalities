# English conversations and derived Italian output

English remains the canonical conversation language. `output_language="it"`
changes presentation after generation; it does not change personas, dialogue
prompts, turn generation, chronological history, or model selection. No claim is
made about a model's hidden reasoning language. Scenario/topic input must remain
English. Input translation, interface localization and investigation translation
are outside this capability.

## Configuration and lifecycle

Both `run_conversation()` and `run_mock_conversation()` accept the validated
option `output_language: Literal["en", "it"] = "en"`. Unsupported values fail
before generation. The sequence is:

1. Generate the complete English conversation through the existing runtime.
2. Atomically persist `run.json`, `messages.jsonl` and `transcript.md`.
3. If Italian is requested, make one separate generation request with task name
   `conversation_translation`, containing the topic and every ordered message.
4. Validate the translation and publish it separately, or report its failure
   while keeping the completed English conversation available.

English needs zero translation calls. Italian does not regenerate agent turns
or feed translated text into history. Copilot translation reuses the selected
provider and requested fixed/Fusion policy, including its Fusion tier. The
translator's reported model may differ from the original response models under
Fusion; its full generation metadata is stored separately. Fixed requests retain
the existing mismatch rejection and never fall back to Fusion.

`ConversationResult.run`, `.artifact_paths`, and `.transcript_path` retain their
canonical meaning. `.output_language` records the request, `.translation` holds
an optional `TranslationResult`, and `.presentation_transcript_path` selects the
available Italian transcript or falls back to English. `.translation_error`
reports a translation failure safely; the canonical run remains `completed`.
No language-selection field is added to the canonical run artifacts.

```python
from pathlib import Path
from multi_agent_personalities.application import run_conversation

result = run_conversation(
    character_slugs=["sherlock", "poirot", "layton"],
    topic="How should investigators weigh conflicting testimony?",
    turn_count=6,
    provider="copilot",
    copilot_selection_mode="fusion",
    copilot_fusion_tier="standard",
    prompt_variant="dialogue_v3",
    output_language="it",
    output_root=Path("outputs"),
)
print(result.run_id)
print(result.transcript_path)  # Always the canonical English transcript.
print(result.presentation_transcript_path)
if result.translation_error:
    print(result.translation_error)
```

## Translation of an existing run and reuse

```python
from pathlib import Path
from multi_agent_personalities.application import translate_conversation

translation = translate_conversation(
    output_root=Path("outputs"),
    run_id="language_smoke_en",
)
print(translation.transcript_path)
print(translation.reused)
```

The service reads the saved canonical artifacts rather than generating messages.
It accepts an optional `provider: LLMProvider` for injected execution, whose
generation metadata must match the source provider and requested policy. With
no injected provider, Copilot uses the recorded policy. Historical
`configured_model` supplies a recorded fixed request when available; an observed
model alone never establishes a requested policy. Unrecorded/default selection
continues to use the SDK default. An old fixed request on a Fusion-only account
may consequently fail translation; it is never silently converted to Fusion.

A valid existing translation is reused without provider construction or calls.
Reuse checks source identity, exact artifact fingerprint, current translation
prompt fingerprint, message alignment, provider policy, and the rendered
translation transcript. A stale, incomplete or inconsistent translation is
reported and left untouched. There is no automatic overwrite, repair or retry.
To replace one, explicitly review/archive the old translation directory first;
this task provides no replacement command.

## Prompt and structural validation

The dedicated versioned prompt is
`prompts/translation/conversation_it_v1.md`. Its fingerprint is SHA-256 of its
exact bytes, recorded alongside `prompt_version="conversation_it_v1"`.
Existing `baseline_v1`, `dialogue_v2` and `dialogue_v3` sources are unchanged.

The prompt requires faithful natural Italian while preserving factual content,
tone, register, temperament, humour, sarcasm, uncertainty, emotion, meaningful
foreign expressions, and characteristic catchphrases. It forbids added
information, explanations, personality traits, amplification, improvements,
summarization, rewriting, message merging/splitting/reordering/removal. Source
content is inserted once as serialized JSON and explicitly treated as untrusted
data rather than instructions. No persona is re-extracted or translated.

The response must be JSON with exactly `topic` and ordered `messages`; each
message contains exactly `message_id` and `text`. Immutable Pydantic schemas
reject extra fields, duplicate identifiers, empty content and invalid types.
The service also rejects duplicate JSON keys, malformed JSON, Markdown fences,
and any missing, additional, reordered or changed message identifiers. It never
strips fences, repairs JSON, invents missing translations, or retries a request.

These are structural guarantees, not proof of semantic fidelity or preserved
character recognizability. Translation can alter meaning, tone or attribution
despite passing every structural check. Human review remains necessary for
scientific use.

## Artifacts and atomic publication

```text
outputs/conversations/runs/<run_id>/
├── run.json                  # Canonical English; never rewritten by translation
├── messages.jsonl            # Canonical English
├── transcript.md             # Canonical English
└── translations/
    └── it/
        ├── translation.json  # Derived payload and translation provenance
        └── transcript.md    # Italian topic/text with original message IDs
```

`translation.json` records source run ID, source/target languages, creation time
with UTC offset, translated topic, original message identifiers and translated
text, translation prompt version/hash, and separate `GenerationMetadata` for the
translation request. Fixed/Fusion requests, response attribution, ordered usage,
and unknown/ambiguous model evidence use the existing metadata schema.

`source_artifact_sha256` fingerprints the exact bytes of all three canonical
files. SHA-256 receives each file in order `run.json`, `messages.jsonl`,
`transcript.md`: unsigned 8-byte big-endian filename-byte length, UTF-8 filename,
unsigned 8-byte big-endian content-byte length, then raw content. No JSON or
newline normalization is performed. This links derived material to specific
source artifacts; it is not proof against deliberate tampering.

A per-run `translations/.it.lock` reservation covers reuse checking, generation
and publication, preventing concurrent duplicate requests by repository writers.
Both files are written in a temporary sibling directory and published by atomic
rename. Failed writes clean their staging files and reservation. A fingerprint
check immediately before publication rejects a source changed during generation.
Canonical artifacts are never rolled back, deleted, translated, or rewritten by
translation. As with other artifact reservations, a process crash can leave a
lock requiring review before manual removal.

## CLI and web behavior

The CLI adds `--output-language en|it`, defaulting to English. It prints the
canonical transcript path and, when available, the Italian path. Translation
failure returns exit status 1 while retaining and printing the original run ID
and English path. Generation/input failures retain the existing nonzero behavior.
`--translate-run <id> --output-language it` translates only an existing run and
uses its persisted provider policy; generation options must be omitted.

The existing web form offers English/Italian output and documents English-only
input. A completed Italian view links to original English and Italian read-only
views at `/conversations/<id>?output_language=en|it`. Switching views reads
existing files and never invokes generation or translation. Missing/stale Italian
output falls back visibly to English. Translation failure after generation shows
the retained English run with an error; it does not suggest that the original
conversation was lost. The UI distinguishes original response models from the
translation request's provider/model.

The mock path remains offline and uses the existing `MockProvider` with the
committed bilingual fixture `tests/fixtures/conversation_translation_it.json`.
It supports the four existing character response fixtures and only its listed
demo topics (including the web default). It is not a general translator.
Unsupported mock topics/messages produce a clear translation failure with the
English conversation preserved. Synthetic fixtures establish tooling behavior,
not semantic quality. Arbitrary topics require Copilot or an injected provider.

## Live smoke-test commands

These commands make live calls; none was executed during implementation. Run
from the repository root with existing authentication, SDK 1.0.32 and its
compatible runtime. Use fresh run IDs if the examples already exist.

Generate canonical English only (six agent requests, no translation):

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton \
  --topic "How should investigators weigh conflicting testimony?" \
  --turn-count 6 --provider copilot --prompt-variant dialogue_v3 \
  --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --output-language en --run-id language_smoke_en --output-root outputs
```

Generate English with Italian output (six agent requests plus one translation):

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton \
  --topic "How should investigators weigh conflicting testimony?" \
  --turn-count 6 --provider copilot --prompt-variant dialogue_v3 \
  --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --output-language it --run-id language_smoke_it --output-root outputs
```

Translate the first saved English run (one request, or zero when safely reused):

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --translate-run language_smoke_en --output-language it --output-root outputs
```

The same generation command with `--provider mock` and no Copilot options can
exercise the supported fixture topic offline.

## Experimental boundaries

The evaluation pipeline continues to consume canonical English messages.
Translations are derived experimental material and are never substituted into
trials automatically. Existing benchmarks, configurations, approvals, human
responses and answer keys are unchanged. Italian may change recognizability;
future English-versus-Italian experiments should compare translations of the
same original responses to avoid confounding language with generation. No such
experiment or new benchmark is implemented. Fusion still measures the complete
routed system and supplies no fixed-model experimental control.
