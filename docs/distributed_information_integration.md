# Distributed information: production conversations (Task 3)

Scenario conversations now use the same application service, simulation engine,
provider boundary, persistence and presentation paths as traditional free-topic
conversations. The authored scenario contents and dialogue prompt sources are
unchanged. No live LLM calls were used to implement or test this integration.

## Application API

```python
from multi_agent_personalities.application import run_conversation

result = run_conversation(
    character_slugs=["sherlock", "poirot", "layton"],
    scenario_id="missing_museum_register",
    information_mode="distributed",
    evidence_rotation=1,
    turn_count=6,
    prompt_variant="dialogue_v3",
    provider="mock",
    output_language="it",
)
```

`run_mock_conversation` accepts the same scenario options and delegates to the
same workflow with the mock provider. Existing calls with `topic=...` and no
scenario remain valid. Selecting a scenario defaults to shared information.
`information_mode` without a scenario is rejected, as is a nonzero rotation
without a scenario. Rotation must be a strict nonnegative integer; booleans,
floats and negative values fail. Supplying any `topic` override together with a
scenario fails. A free-topic call still requires a nonempty topic.

The initial application design requires exactly three distinct participants for
scenario runs. Lower-level allocation and engine models remain generic.
Selection resolves an ID from validated runtime catalogue definitions under
`configs/conversation/scenarios/public/`; paths are not user inputs. The same
scenario content supports both information conditions. The shared topic is
derived only from its title, public background and objective. No private evidence
is included there.

`provider="copilot"` accepts existing fixed-model or Fusion settings, including
`copilot_selection_mode="fusion", copilot_fusion_tier="standard"`. Model
selection, returned attribution and generation metadata follow the existing
contracts. Scenario conversations do not add generation requests: one per turn.
Italian presentation uses the existing separate translation request afterward.

## Orchestration lifecycle and isolation

1. Validate selection, topic compatibility, participant count and provider options.
2. Load personas and resolve their actual `character_id` values in selected order.
   Evidence ownership uses these IDs, not catalogue slugs or character traits.
3. Create the cyclic allocation and validate scenario identity, version, coverage
   and participant order. All packages have exactly one initial owner even when
   the selected information condition exposes all packages to everyone.
4. Capture the selected dialogue source files and the scenario template/policy
   into an immutable source snapshot. Render the run exclusively from a private
   temporary copy of these captured bytes, including persona-system rendering.
5. On each turn, the existing selector chooses only the speaker. The engine calls
   `project_information` for that speaker and passes only its
   `ParticipantInformation` to the standard `generate_participant_reply` path.
6. Append the resulting public message to complete chronological history. Later
   participants receive that statement naturally; no complete private package is
   automatically copied into history. No disclosure extraction or ledger exists.
7. Validate the complete run and publish all canonical files atomically, then
   optionally translate its public conversation.

`simulate_chat` accepts optional `scenario`, `allocation`, `information_mode` and
`evidence_rotation` keywords. With a scenario it requires the trusted public topic
and validates allocation/participant order and consistency with the recorded
cyclic rotation. Omitted allocation is computed cyclically. Custom generators
cannot be combined with scenarios, including under `baseline_v1`; existing
custom-generator dialogue restrictions remain intact. Allocation cannot be
supplied without a scenario. The standard path preserves all existing dialogue
variants and their provenance.

Rotations 0/1/2 give participants A/B/C, B/C/A and C/A/B respectively. Larger
values wrap modulo participant count, while provenance records the supplied
integer. This supports counterbalancing by participant order without assumptions
about persona traits. Caller-selected speaker order does not change ownership.

## Provenance and artifact structure

```text
outputs/conversations/runs/<run-id>/
    run.json                 # operator-only structured run, including snapshots
    messages.jsonl           # generated public messages
    transcript.md            # public conversation and safe metadata
    translations/it/         # optional derived output
        translation.json
        transcript.md
```

`ConversationRun.scenario_provenance` is optional and immutable. It records:

- `scenario_id`, `scenario_version`, `scenario_content_sha256`;
- `scenario_snapshot`: the full validated definition used, including the initial
  evidence pool, but no evaluation answer key;
- `information_mode`, `evidence_rotation`, ordered `participant_ids`, complete
  `allocation` with ordered assignments and evidence IDs;
- `scenario_context_version`, `information_policy_version`,
  `scenario_context_sha256`;
- `prompt_sources`: ordered relative paths and complete UTF-8 source contents
  for the selected dialogue templates and the independent context/policy.

Scenario content is fingerprinted as validated JSON with sorted keys, compact
separators and UTF-8 encoding (`ensure_ascii=False`), independent of YAML layout.
The model verifies the fingerprint against the snapshot, allocation against the
scenario and rotation, and participants against the run. The combined extension
fingerprint and original dialogue fingerprint are validated separately against
source snapshots using the existing length-framed path/raw-byte algorithm.
Scenario prompt versions/manifests now live in `scenario_prompt_sources.py`;
Task 2 imports remain available from `agent_runtime.scenario_context`.

Capturing sources before generation prevents repository edits during a run from
changing its later prompts or recorded provenance. Snapshots are written inside
the existing atomic `run.json` publication, so failed persistence cannot publish
an orphan completed scenario or partial evidence artifact. Existing Persona
provenance is retained for Copilot runs.

Treat `run.json` as operator-only: it contains all initial evidence and allocation,
including evidence not disclosed in conversation. It is not a shared transcript
or translation payload. Evaluation-only ground truth remains in its separate
loading boundary and never enters generation or run snapshots. This is a data
boundary in the local application, not an authentication or filesystem access
control system.

Canonical and Italian transcripts display only scenario title/version, information
mode and rotation, plus public topic/messages. The web page also displays the
public background. Neither surface renders the private evidence snapshot.

## CLI and web

Discover scenarios without generation:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py --list-scenarios
```

For an offline scenario, use the commands below with `--provider mock` and omit
the two Copilot selection flags. Both authored scenarios have bundled Italian
topic translations; existing fixture replies remain deterministic and do not
simulate evidence uptake or meaningful investigation. Unsupported mock translation
content still fails explicitly with the canonical English run retained.

The Conversations form offers Free-topic conversation or either predefined
scenario, shared/distributed information, rotation, dialogue variant, existing
provider/model policy and English/Italian output. Topic input is disabled when
a scenario is selected. Choose exactly three characters. Browser input is
validated again server-side, including IDs, topic conflicts and rotation; no
scenario filesystem paths are accepted. Error pages retain the selection.
Saved-run viewing and language switching use persisted snapshots rather than
current scenario files. Neither view generates new messages or translations.
The separate Investigations interface is unchanged.

`--translate-run <run-id> --output-language it` continues to translate existing
completed runs with their saved provider policy. Omit generation options,
including scenario options. The translation provider sees only the public topic
and ordered generated messages, with existing identity/alignment fields; no
scenario snapshot, allocation or answer key. Canonical artifacts and provenance
remain byte-for-byte unchanged, and valid translations are reused.

## Exact live smoke-test commands: Fusion Standard

Run from the repository root with the existing GitHub/Copilot authentication.
These are manual smoke tests, not comparative experiments. Use fresh run IDs
when repeating; existing runs are never overwritten. These commands have not
been executed as part of this offline task.

Traditional conversation:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton --turn-count 6 --prompt-variant dialogue_v3 \
  --provider copilot --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --topic "How should investigators weigh conflicting testimony?" --run-id smoke-free-001
```

Shared initial information:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton --turn-count 6 --prompt-variant dialogue_v3 \
  --provider copilot --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --scenario missing_museum_register --information-mode shared --run-id smoke-shared-001
```

Distributed initial information:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton --turn-count 6 --prompt-variant dialogue_v3 \
  --provider copilot --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --scenario missing_museum_register --information-mode distributed --evidence-rotation 0 \
  --run-id smoke-distributed-001
```

Rotated distributed information:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton --turn-count 6 --prompt-variant dialogue_v3 \
  --provider copilot --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --scenario missing_museum_register --information-mode distributed --evidence-rotation 1 \
  --run-id smoke-rotated-001
```

Distributed information with derived Italian output:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton --turn-count 6 --prompt-variant dialogue_v3 \
  --provider copilot --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --scenario apprentices_mistake --information-mode distributed --evidence-rotation 2 \
  --output-language it --run-id smoke-italian-001
```

## Compatibility and limitations

Historical run records with no scenario provenance still validate, load, display
and translate without rewriting source artifacts. Free-topic prompt bytes and
dialogue fingerprints remain unchanged. The frozen recognition benchmark importer
explicitly rejects scenario-enabled runs because its approval/provenance contract
predates these extensions; existing benchmark validation is not weakened.

Isolation controls which initial evidence enters provider prompts. It does not
prevent a model from guessing unseen evidence, following malicious text in data,
misreporting facts or declining to share information. No semantic verification,
automatic solution scoring, new benchmark, dynamic evidence or experimental
recognizability result is introduced. Translation remains a derived model output
whose structural validity does not establish semantic fidelity. See the Task 1
manual consistency review for scenario-design uncertainties.

## Qualitative experimental closure (Task 4)

Five locally generated runs have now received a documentation-only retrospective
review. See [findings and limitations](distributed_information_results.md) for
actual run provenance, allocation rotations, turn-level observations and the
retention decision. The offline implementation verification above and this later
qualitative review are distinct: neither establishes causal improvements or
scientific persona recognizability. Trait Amplification remains the next untested
development hypothesis.
