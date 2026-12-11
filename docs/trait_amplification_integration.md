# Trait Amplification: standard conversation integration (Task 3)

Implemented on 2026-12-11 after mechanism checkpoint
`a5a11afad439a3085539c61caa85910a7be61f36`. The standard service, engine,
persistence, CLI and Conversations web interface now support explicit behavioral
amplification. [Profiles](trait_amplification_profiles.md) and the
[single-reply mechanism](trait_amplification_runtime.md) are preserved. No live
experiments were executed. Behavioral differentiation and improved recognizability
remain hypotheses, not implementation results.

## Configuration and supported combinations

`run_conversation()`, `run_mock_conversation()` and `simulate_chat()` accept:

```python
trait_amplification: Literal["off", "behavioral_v1"] = "off"
```

`behavioral_v1` maps to mechanism `behavioral_amplification_v1`. Unsupported
values fail before generation. Selection is independent of `baseline_v1`,
`dialogue_v2`, `dialogue_v3`, free-topic/scenario selection and shared/distributed
information. No profile activates implicitly and a selected conversation cannot
mix amplified and unamplified participants.

| Application combination | Result |
|---|---|
| `off`, Mock or Copilot, any existing supported character set | Existing behavior |
| `behavioral_v1`, Copilot, any distinct subset of at least two of Holmes/Poirot/Layton | Supported with exact compatible Persona sources |
| `behavioral_v1`, scenario | Same three-character requirement as existing scenario conversations; both information modes and rotations supported |
| `behavioral_v1`, Copilot SDK default, fixed model or Fusion | Existing model-selection and attribution contracts retained |
| `behavioral_v1`, application Mock | Rejected: synthetic Persona fixtures do not establish exact compatibility with authored live-Persona profiles |
| `behavioral_v1`, Kogoro or another character without an authored profile | Rejected; no silent partial amplification or substitute profile |

English canonical generation and derived Italian presentation remain supported.
The lower-level engine can use an injected recording/mock provider with actual
compatible Persona captures for offline tests. This does not change application
Mock selection or replace its synthetic Personas with live ones.

```python
from multi_agent_personalities.application import run_conversation

# This example requests generation; it was not executed as a live call.
result = run_conversation(
    character_slugs=["sherlock", "poirot", "layton"],
    scenario_id="missing_museum_register",
    information_mode="distributed",
    evidence_rotation=0,
    trait_amplification="behavioral_v1",
    turn_count=6,
    prompt_variant="dialogue_v3",
    provider="copilot",
    copilot_selection_mode="fusion",
    copilot_fusion_tier="standard",
)
```

## Execution and exact Persona binding

The [application service](../src/multi_agent_personalities/application/conversation_service.py)
validates configuration before any provider generation request. For enabled
runs, `_load_personas` captures the **same raw bytes used to instantiate the
actual generation Persona**, their repository-relative resolved path and raw
SHA-256. `CapturedPersona` stores the UTF-8 text without trimming or newline
normalization, preserving its original bytes when encoded again.

[Profile resolution](../src/multi_agent_personalities/application/behavioral_selection.py)
uses the selected character's canonical authored
`configs/behavioral_profiles/<character_id>_v1.yaml`, not a user-provided path.
It passes the captured source bytes into `load_behavioral_profile` and validates
schema/version, character identity, contained source path, exact fingerprint
and every supporting field/index/quotation. The profile's declared path/hash
must also equal the captured generation source's path/hash. A matching character
ID or an independently reread Persona is insufficient.

The loader's optional `source_persona_bytes` input allows this binding without
a second source-byte read. Its default behavior for Task 1 callers remains
unchanged. A shared, I/O-free domain validator performs the same exact
fingerprint/reference checks during loading and saved-run validation. No
Persona regeneration, fingerprint repair or profile redesign is performed.
Missing, incompatible or unsupported inputs produce actionable errors before
provider construction/generation; web configuration errors omit operator content
and preserve their detailed causes in logs.

The engine accepts the explicit additional inputs:

```python
behavioral_profiles: Sequence[BehavioralProfile] = ()
persona_snapshots: Sequence[CapturedPersona] = ()
```

When enabled, profiles and captures must each cover exactly the participant
identities. Duplicate character/profile IDs, missing/extra records, invalid types
and source/Persona mismatches fail. Input ordering may differ; bindings are
normalized to participant order. When disabled, supplied profiles/captures are
rejected rather than silently ignored. Incompatible custom reply generators are
also rejected.

At entry the engine verifies that each participant's actual Persona equals the
Persona parsed from its captured bytes, then creates a private runtime Persona
copy from that capture. This matters because the existing Persona schema itself
is mutable: later mutation of a caller's Persona object cannot change the run's
captured generation inputs. Profiles, raw captures and bindings are immutable.

Each turn still uses `SpeakerSelector` solely to choose the next character.
The engine looks up **that speaker's** profile by character ID and passes it to
`generate_participant_reply`, with the complete public history and only the
speaker's permitted scenario projection. Repeated or reordered speakers work;
there is no round-robin assumption in profile selection. Exactly one existing
provider generation method is called per turn, with unchanged metadata handling.
There is no classifier, behavioral role scheduler, hidden reasoning stage or
additional generation stage.

## Captured sources and immutable provenance

Enabled free-topic runs capture the selected dialogue sources and amplification
template before the first turn. Enabled scenario runs additionally capture the
existing scenario template/policy in the same source-read pass. All rendering
uses a private temporary directory reconstructed from those captured bytes via
`_prompt_directory`. Profile or source-file changes during generation do not
alter later turns or retrospectively change their recorded hashes.

The [new immutable models](../src/multi_agent_personalities/models/behavioral_run.py)
record the following in optional `ConversationRun.amplification_provenance`:

| Field | Meaning |
|---|---|
| `condition` | Exactly `behavioral_v1` |
| `mechanism_version` | Exactly `behavioral_amplification_v1` |
| `bindings` | Ordered participant associations, one per run participant |
| Binding `character_id` | Explicit ownership |
| Binding `profile_snapshot` | Complete validated definition, including profile ID/version and operator authorship |
| Binding `profile_content_sha256` | Canonical validated-content hash |
| Binding `persona_snapshot` | Character identity, source path/hash and exact raw UTF-8 Persona text |
| `prompt_sources` | Selected dialogue sources followed by the amplification template, with relative paths and complete source text |
| `amplification_template_sha256` | Independent source-template fingerprint |

Existing `persona_sources` must agree exactly with each captured Persona.
Bindings must agree with participant order, source identity, profile fingerprints
and supporting references. The dialogue source manifest and its fingerprint
must match the selected variant. With a scenario, both provenance records must
contain identical dialogue snapshots. Scenario sources remain in
`scenario_provenance` under its original manifest and hash rules: amplification
sources are **not** appended to that historical source list or hash input.

Run validation uses captured content and version manifests without rereading
current Persona, profile or prompt files. This permits reload even after those
files change or disappear. The hashes validate internal consistency, not
cryptographic authenticity against a person who rewrites content and all of its
hashes together. Optional provenance cannot independently prove provider-side
inputs if metadata is removed or fabricated outside the application.

Fingerprint contracts remain independent:

- Persona: SHA-256 of exact raw source bytes used for loading.
- Dialogue: existing ordered, length-framed relative paths and raw bytes.
- Scenario content/context: existing canonical JSON and source framing,
  respectively; historical semantics unchanged.
- Behavioral profile: existing sorted compact UTF-8 JSON with
  `ensure_ascii=False`, retaining authored list order and operator metadata.
- Amplification template: existing relative path/raw bytes, each framed by an
  eight-byte big-endian byte length.

Pure version/selection rules now live in `behavioral_versions.py`, with domain
profile hashing in `models.behavioral_profile`. The Task 2 public helper imports
remain re-exported from `behavioral_prompt_sources.py`. This dependency direction
lets provenance models validate snapshots without importing application loaders
or introducing cold-import cycles. Algorithms and version values are unchanged.

## Persistence and public boundaries

The existing atomic writer publishes `run.json`, `messages.jsonl` and
`transcript.md` only after successful generation and validation. Full profiles,
raw Personas and prompt source snapshots appear only in operator-only
`run.json`. No extra files or sidecar publication stages are introduced. A
failed generation publishes no completed run; a failed write cleans the reserved
temporary directory using the existing atomic publication path.

Public English/Italian transcripts add only the condition and mechanism version
for amplified runs. Web completed/saved views also display those two values.
They do not render authored instructions, references, hashes, profile IDs,
authorship or private scenario evidence. Presentation uses the saved run's
provenance, not current selected configuration.

The translation provider payload is unchanged: run ID, language labels, public
topic and ordered public messages with their existing speaker/alignment fields.
No amplification condition, profiles, captured Personas, allocation or source
provenance is added to that provider input. Safe amplification display metadata
is derived from the saved English run when rendering the Italian transcript.
Translation remains a separate existing request after canonical publication;
its failure preserves the completed English conversation.

For disabled/historical runs the optional provenance is absent and the public
condition property presents `off`. Serialization omits the new optional field
when `None`, rather than inserting a new null key into historical canonical
JSON. Disabled transcript bytes and all other serialization fields are retained.
The saved reader validates without rewriting historical artifacts.

## CLI and web controls

The CLI accepts `--trait-amplification off|behavioral_v1`, default `off`.
Selecting amplification with synthetic Mock inputs, unsupported participants or
incompatible sources fails with an actionable error. `--translate-run` uses
saved provenance and rejects an enabled generation flag.

The Conversations form has an independent **Trait Amplification** selector:
**Off** (default) or **Behavioral V1**. Server-side validation enforces the mode,
compatible provider and authored participants; the application performs exact
source validation. Failed configuration retains the selected value and displays
a field error. Completed/saved English and Italian views derive the selection
and displayed mechanism version from persisted provenance. Existing scenario,
free-topic and investigation workflows are otherwise unchanged; no investigation
code or controls are modified.

## Task 4 comparison commands (manual, not executed)

Use unique run IDs for each repeat. A distributed pair matching the requested
Fusion Standard settings can be generated with:

```bash
for condition in off behavioral_v1; do
  PYTHONPATH=src .venv/bin/python -u scripts/run_conversation.py \
    --characters sherlock poirot layton \
    --scenario missing_museum_register --information-mode distributed \
    --evidence-rotation 0 --trait-amplification "$condition" \
    --turn-count 6 --prompt-variant dialogue_v3 --provider copilot \
    --copilot-selection-mode fusion --copilot-fusion-tier standard \
    --run-id "amp-museum-distributed-r0-${condition}-001"
done
```

For a shared pair, change `--information-mode shared` and use distinct
`amp-museum-shared-...` run IDs. For free-topic pairs, replace the scenario,
information-mode and rotation flags with the same `--topic` in both conditions,
for example `--topic "How should investigators weigh conflicting testimony?"`,
and use distinct free-topic run IDs. For counterbalancing, repeat the distributed
pair with rotations 1 and 2 and unique repeat IDs. Add `--output-language it` only
when derived presentation is needed; compare canonical English messages for the
primary analysis. All commands above are examples requiring authorized local
provider access; none was run live in this task.

Hold Persona bytes, dialogue variant, scenario content/mode, turn budget and
provider selection constant within declared comparisons. Keep independent
repeats and counterbalance speaker order/evidence timing where the experimental
design requires it. Fusion is a routing policy rather than a fixed underlying
model: inspect per-turn observed attribution and preserve unknown attribution.
The stored seed alone does not establish deterministic provider sampling.

The frozen `three_personas_v1` recognition importer now explicitly rejects any
amplified source run, before its historical configuration checks. The bilingual
benchmark derives from that frozen approved package rather than admitting raw
new conversation runs directly. Existing answer keys, configurations, approvals
and historical artifacts are unchanged. Future amplified recognition experiments
require separately declared conditions, provenance and approval; this task adds
no new benchmark or automatic behavioral score.

## Offline verification and limitations

[Integration tests](../tests/test_trait_amplification_integration.py) exercise
all dialogue variants, free/shared/distributed conditions, all three rotations,
fixed/Fusion selection and repeated/reordered speakers with recording providers.
They inspect actual final provider inputs, complete history, ownership, private
evidence boundaries, exact raw-byte binding, immutable sources, source mutation
before/during generation, reload without current inputs, fingerprint tampering,
failed publication and public translation payloads. Additional tests cover
selected two-character subsets and SDK-default routing.
[Delivery tests](../tests/test_trait_amplification_delivery.py) exercise CLI and
HTTP controls, actionable failures, saved views and English/Italian metadata.
Fresh processes exercise the new domain/source/application import entry points.
Task 1 and Task 2 tests/goldens remain intact.

The [disabled-artifact fixture](../tests/fixtures/pre_amplification_integration_hashes.json)
was captured by executing code exported from the actual Task 2 checkpoint,
not by treating the changed implementation as its own baseline. It pins SHA-256
of all three canonical files across three dialogue variants and traditional,
shared and distributed conversations. All nine cases must remain byte-identical.

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_trait_amplification_integration.py tests/test_trait_amplification_delivery.py
PYTHONPATH=src .venv/bin/python -m pytest -q
git diff --check
```

Verification on 2026-12-11: all 148 new integration/delivery tests passed;
the complete offline regression passed with **2,150 tests**. `git diff --check`
passed. Task 1 profiles, the Task 2 template and historical artifacts are unchanged.

These checks establish deterministic construction, ownership and artifact
consistency. They do not establish that an LLM follows tendencies, avoids
stereotypes/repetition, preserves every evidential distinction or becomes more
recognizable. Source snapshots cannot prevent guesses or model-level prompt
injection in supplied content. The caller must keep unauthorized facts out of
public topic/history and authored inputs. Profile evidence still has the
methodological limits described in Task 1, including Layton's curated source
base; no fourth profile or completed four-character study is supplied.

The Task 2 prompt overhead remains 3,470/3,568/3,611 added characters for
Holmes/Poirot/Layton respectively. Operator-only snapshots additionally enlarge
`run.json`; they are not repeated in public messages or translation inputs.
Investigation integration, dynamic scenarios, Persona/profile redesign, dialogue
V4, additional reasoning stages, live comparisons and behavioral evaluation
remain outside this task.
