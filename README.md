# Multi-Agent Fictional Personalities

## Project summary

This project builds fictional-detective agents for two connected goals. The
primary quantitative goal is to test whether blind raters can attribute their
generated messages to the intended character above chance. The second goal is
to let the agents participate in a user-moderated game of *Sherlock Holmes:
Consulting Detective*, providing a structured setting for individual behavior
and qualitative or exploratory group-dynamics observations.

The project does not try to prove that an LLM "is" a character. It studies
whether conditioning an LLM on structured persona profiles produces outputs
that blind raters can identify above chance. It does not claim that a model
authentically is, understands, or reproduces a fictional character's identity.

**Profile:** Individual Track B, mixed project.

The project has two distinct parts:

- a build component for persona extraction, conversation simulation, logging,
  web and CLI interaction, and evaluation tooling;
- a study component for controlled blind evaluation of persona recognizability
  and secondary investigation-session observations.

The currently implemented work mostly covers the build and local
reproducibility components. The final study has not been completed.

## Current implementation status

Distributed Information Tasks 1–3 are implemented, and Task 4 closes the first
local qualitative review of five saved Copilot Fusion Standard conversations.
The [findings](docs/distributed_information_results.md) support retaining the
feature for complementary evidence sharing, with later repetition and weak
behavioral personality differentiation still present. These are exploratory
observations, not statistically significant or causal results. Trait Amplification
[Task 1](docs/trait_amplification_profiles.md) provides three source-validated
behavioral profiles. [Task 2](docs/trait_amplification_runtime.md) adds an optional
single-reply amplification mechanism. [Task 3](docs/trait_amplification_integration.md)
integrates explicit off/behavioral_v1 selection, exact Persona binding, captured
sources and persisted provenance into the standard pipeline, CLI and web UI.
It is off by default; application Mock Personas are incompatible when enabled.
Behavioral effects and experimental validation remain unverified.
Recognizability remains the primary quantitative evaluation objective.

The normal investigation lobby exposes exactly three validated English demo
cases, with only Demo 1 currently launchable. Demo 2 and Demo 3 remain fully
integrated but are disabled pending refinement after the real agents work.
Development/tests can opt in with `create_app(include_deferred_cases=True)`;
this does not enable synthetic compatibility cases. Retained synthetic fixtures are available only through explicit test or
developer injection paths. User-supplied provenance stays under
`data/raw/investigation/`; normal runtime loading uses spoiler-free derived
definitions and assets under `configs/investigation/`. Eligible authoritative
sections become provenance-bearing `RevealedInformation`. London-address,
Carlton-interior, and four-digit time-code references work offline.

Case resource images remain player-visible, but image viewing alone never adds
agent knowledge. Verified public transcriptions live under
`configs/investigation/resources_text/` with source document, page, region,
and local-asset provenance. A resource enters later discussion and official
answer contexts only after an explicit immutable consultation. London maps and
the Demo 3 floor plans are human-mediated and cannot be injected into prompts.
Private answer elements, scoring, Holmes benchmarks, and long solutions remain
in separately lazy conclusion repositories.

The repository currently provides structured synthetic persona fixtures for
Sherlock Holmes and Hercule Poirot, deterministic local mock responses,
round-robin multi-agent simulation, and explicit per-run message history.
Immutable `Message` and `ConversationRun` models validate results, and atomic
persistence safely publishes each completed run.

Copilot conversations use the complete generated Sherlock/Poirot profiles in
`outputs/sherlock/` and `outputs/poirot/`; mock conversations retain their
synthetic test Persona fixtures. Layton uses his evidence-grounded curated V2
candidate for Copilot and retains the historical candidate for mock; see
[Layton evidence and limitations](characters/layton/README.md). Kogoro retains
his existing manually curated candidate. `configs/characters.yaml` declares explicit
`live_persona_path` values, resolved and validated with the existing `Persona`
model and catalog identity checks. Missing or invalid live configuration fails
before provider construction, with no fallback to synthetic profiles. These
profiles have not been scientifically validated for recognizability.

Both delivery interfaces remain available:

- a command-line conversation interface;
- a server-rendered FastAPI/Jinja web interface with validation, safe error
  states, loading feedback, ordered transcript rendering, and visible run and
  artifact paths.

Sprint 4 formally completed this local web workflow in commit
`b48636ae6fffbb73f9cf65adaf848dd4792e5633`; its
[completion record](docs/sprint_4_completion.md) documents the historical
verification result of 189 passing tests. The web and CLI delivery layers
reuse the framework-independent conversation application/runtime logic rather
than duplicating simulation or persistence behavior.

Route and startup tests cover the web boundary. The offline `mock` conversation
provider needs no API key and makes no network request; Copilot also supports
live conversations with fixed or Fusion selection policies. Deterministic mock
fixtures support local development and reproducibility, while the local Copilot
scenario review provides exploratory observations. Neither establishes persona
recognizability. OpenAI-backed conversation execution is not implemented or
verified. A two-character technical mock pilot now exercises blind trial
generation, local rating, response persistence, and analysis. It verifies the
pipeline only. The final study targets four characters. Professor Layton and
Kogoro Mori are integrated conversation candidates with manually curated Personas
and summary-based evidence. A scientifically interpretable evaluation remains
future work.

Sprint 5 completed the generic offline foundation. It remains network-free and
requires no API key, genuine rater responses, or live-provider measurements.
The verified closure result is 410 passed, 0 failed, 0 skipped, and 0 warnings
on Python 3.14.4. See the
[Sprint 5 completion record](docs/sprint_5_completion.md).

Supported runtime characters are declared in `configs/characters.yaml`. The
validated loader preserves declaration order and resolves every asset path
relative to that catalog file, independently of the current working directory.
The existing mock persona and response assets remain under `tests/fixtures/`
temporarily; moving runtime assets into a production-owned directory is future
cleanup rather than part of the catalog refactor.

The completed foundation includes the validated catalog, configurable
participant application boundaries, a data-driven conversation UI, the
standalone speaker-selector contract, and participant-bound deterministic mock
providers. The
application service supplies `RoundRobinSelector` by default, while the engine
requires a `SpeakerSelector` and resolves its validated character ID to the
participant-owned provider. The provider boundary now returns validated
`GenerationResult` values with deterministic mock metadata. Persona extraction
consumes `result.text`; agent runtime now stores both `result.text` and the
complete metadata in each new `Message`. Legacy messages without nested metadata
remain readable, and no metadata is shown in transcripts, CLI output, or web UI.
Sprint 6 added the framework-independent deterministic investigation
foundation. The original round workflow remains covered as private historical
compatibility code; it is no longer part of the browser contract. It does not
provide investigation persistence, CLI delivery, live-provider execution,
automatic actions, scoring, or recognizability evaluation of investigation
output. See the
[Sprint 6 completion record](docs/sprint_6_completion.md).

The redesigned Sprint 6 application path now uses persistent leads,
chronological visits, explicit globally retained information, and repeatable
bounded conversation segments. Optional analyses, hypotheses, and decisions
are visit-aware and do not gate navigation or discussion. Explicit Lead/Visit
finalization uses retained history and requires no analysis or decision per
visit. The original round workflow is isolated from public exports and from
all active web routes, presentation helpers, templates, and browser scripts.

Sprint 7 exposes the Lead/Visit workflow in the existing main FastAPI/Jinja
application. The browser delivery uses catalogue-backed mock participants, a
process-local registry, semantic lead navigation, chronological visits,
repeatable bounded discussions, a resource workspace, explicit finalization,
and a completed read-only archive. Investigation state is not persisted and
vanishes when the application process restarts. See the historical
[original verification record](docs/sprint_7_completion.md) and the final
[redesign completion record](docs/sprint_7_redesign_completion.md). The later
[case-catalogue integration completion record](docs/sprint_7_case_catalogue_completion.md)
documents the six-task catalogue, reference, resource, and UX closure.

The case-catalogue foundation loads immutable synthetic case definitions from
`configs/investigation/cases/`. A catalogue-backed session stores the selected
`case_id` and an immutable copy of its opening, never the full definition.
The normal lobby selects one of those local cases and the investigators; the
server—not the browser—resolves its title and opening. Lead entry accepts the
case's physical reference, creates one persistent semantic lead with an
internal `lead_id`, and requires an explicit revisit to append another
chronological `LeadVisit`. Case-specific resource references support ordered
multiple maps, newspapers, a shared directory and informants, documents, and
initially hidden handouts.

The three integrated demo cases and their local assets derive only from the
user-supplied provenance package. The longer case, *The Demise of a
Teetotaller*, is not integrated.
Later user-owned material should be added by creating a validated case YAML,
declaring its resource in `configs/investigation/resources.yaml`, placing the
owned asset below the catalogue asset root with a safe relative path, and
adding a strict same-case resource-text definition. Agent-readable definitions
must contain verified public text and provenance; player-only images must have
an empty payload and `agent_readable: false`. Run catalogue, consultation,
Lead/Visit, HTTP E2E, and full regression suites afterward.

### Implemented workflows

- validated persona loading and deterministic local single-agent generation;
- deterministic multi-agent conversations through application, CLI, and web;
- atomic persistence for conversation runs;
- technical evaluation-pilot preparation, rating, and analysis tooling; and
- deterministic Lead/Visit investigation orchestration with authored
  disclosure, revisits, repeatable discussions, explicit resource
  consultation, and case-specific terminal flows through the local web app.

## Technical blind-evaluation pilot

Prepare the fixed pilot (three neutral topics, three six-turn conversations,
six balanced trials, seed 42), then start its separate local rater interface:

```bash
python scripts/prepare_evaluation_pilot.py
python scripts/run_rater_web.py --pilot-id <pilot-id>
```

The first command prints the generated pilot ID and directory. The rater app
defaults to <http://127.0.0.1:8001/>. Recompute analysis after responses with:

```bash
python scripts/analyze_evaluation_pilot.py --pilot-id <pilot-id>
```

Pilots are atomically published under `outputs/evaluation/pilots/<pilot-id>/`
with `pilot_manifest.json`, provenance-free and answer-free
`trials_public.jsonl`, private `answer_key.jsonl`, genuine `responses.jsonl`,
development-only `synthetic_responses.jsonl`, reproducible `analysis.json`,
and `report.md`. Existing IDs are not overwritten. Normal analysis uses only
genuine responses, a 50% chance baseline, and a 95% Wilson score interval.

For automated development only, synthetic responses require the explicit
command `python scripts/create_synthetic_responses.py --pilot-id <pilot-id>
--confirm-development-only`. They carry `synthetic_data=true`, are never made
by pilot preparation, and must not be represented as human data.
Analyze that separate development file only with `--response-source synthetic`.

## Quick start

From a fresh clone:

```bash
git clone https://github.com/FraPoine/multi-agent-fictional-personalities.git
cd multi-agent-fictional-personalities

python -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python scripts/run_web.py
```

Open <http://127.0.0.1:8000/> and stop the server with `Ctrl+C`. The startup
command resolves the repository's `src/` layout itself; it does not require an
editable install or a manually configured `PYTHONPATH`.

The conversation page is at `/`. The investigation list and creation page is
at <http://127.0.0.1:8000/investigations>. Investigation execution uses the
committed deterministic mock fixtures, requires no OpenAI API key, and writes
no investigation session artifacts. Its process-local sessions are lost on
server restart; conversation runs continue to use the persistence described
below.

The investigation browser flow is:

```text
select Demo 1 (Demo 2/3 require explicit development opt-in) + both supported investigators
→ opening loaded from CaseDefinition
→ enter a case-aware physical reference and, for Demo 3, select a mode
→ authored sections disclose information and bounded mock discussion remains optional
→ select historical leads or revisit explicitly
→ view human-mediated images and explicitly consult verified readable resources
→ answer, lock, score, and reveal the official solution for Demos 1–2
  or reach Demo 3's authored terminal outcome
→ retain a read-only process-local archive
```

The browser never accepts official answers, points, benchmarks, or solutions
from form fields. Public questions may load with the case, whereas private
answer elements and long solutions are opened lazily after answer lock and
explicit solution reveal respectively. Demo 1 deliberately preserves the
source discrepancy between 140 available answer-element points and the printed
Holmes score of 100. Demo 3 has no official-question or generated-Final-Theory
path; its authored terminal text is the terminal artifact.

## Local web interface

The implemented web flow is:

```text
open page
→ select at least two available characters
→ enter an investigation topic
→ choose 2–12 turns
→ submit
→ run a deterministic local mock conversation
→ view the ordered transcript
→ inspect the run ID and artifact paths
```

The form renders every character in the validated catalog and selects all
currently available characters by default. A submission must contain at least
two unique supported character slugs. All four supported characters are initially
selected. The turn count must be a whole number from `2` through `12`; a blank
topic uses the default case. Choose Mock or Copilot and optionally specify a
Copilot model. The prompt-variant selector defaults to `baseline_v1`; select
`dialogue_v2` explicitly to run the experimental dialogue strategy. The result's
run details display the selected variant. Output is written beneath the
repository's `outputs/` directory. The existing seed value `42` is simulation
configuration, not a Copilot sampling seed. No API-key input is provided.

Start the interface with:

```bash
python scripts/run_web.py
```

The optional arguments are `--host`, `--port`, and `--reload`. Defaults are
host `127.0.0.1`, port `8000`, and reload disabled. For example:

```bash
python scripts/run_web.py --port 8080
python scripts/run_web.py --reload
```

## Conversation prompt variants

`baseline_v1` is the default and preserves the pre-sprint rendered prompt
byte-for-byte, including Persona rendering, placeholder substitution, history
ordering, whitespace, and final newline. Committed golden prompts cover empty
and multi-turn history.

`dialogue_v2` reuses the same validated Persona renderer, adds a shared
conversation policy, then renders topic and chronological history as turn data.
It encourages independent judgment, useful contributions, and natural dialogue
without forced disagreement or invented evidence. Character behavior continues
to come from the selected Persona.

**`dialogue_v2` is an experimental prompting strategy, not a scientifically
validated improvement in character fidelity.** No live comparison is claimed.

`dialogue_v3` is an experimental response to preliminary observations of
convergent strategies, repetition, and potentially superficial characterization.
Unlike V2's general dialogue guidance, it asks the Persona to form a situated
judgment first and selectively attend to details, uncertainties, questions,
explanations, consequences, and actions. It emphasizes personality through
reasoning, decisions, and social reactions, including supported limitations.
It preserves grounding, independent agreement or disagreement, and the complete
chronological context. The hypothesis is that these mechanisms may improve
behavioral differentiation and progression; technical tests cannot establish
recognizability or improvement, and comparative evaluation remains necessary.

Select `dialogue_v3` in the web prompt-variant selector or pass
`prompt_variant="dialogue_v3"` to the conversation service. The mock CLI accepts `--prompt-variant dialogue_v3` and retains
its existing baseline default.

Programmatic selection uses the existing service:

```python
from multi_agent_personalities.application import run_conversation

result = run_conversation(
    character_slugs=["sherlock", "poirot"],
    topic="A mysterious theft",
    turn_count=6,
    provider="copilot",
    prompt_variant="dialogue_v2",
)
```

Both providers accept all three variants. The choice is fixed for all turns and each
turn still makes exactly one provider call. The CLI retains the default baseline.
`run.json` records `prompt_variant` and `prompt_template_sha256`, a fingerprint of
ordered template source files rather than rendered turn content. Legacy runs
without these fields remain readable with unrecorded (`null`) prompt metadata.
See [prompt composition and fingerprint format](docs/architecture.md#conversation-prompt-variants)
for the source manifest and hashing specification. Copilot system-message
handling, Persona files, and investigation prompting are unchanged.

## Conversation CLI

The Sprint 3 CLI remains supported alongside the web interface. Run a six-turn
synthetic conversation from the repository root with:

```bash
export PYTHONPATH="$PWD/src"

python scripts/run_conversation.py \
    --characters sherlock poirot \
    --topic "A valuable document disappeared from a locked room." \
    --turn-count 6 \
    --provider mock \
    --seed 42 \
    --output-root outputs
```

The required options are `--characters` (two or more unique supported slugs)
and `--topic`. Optional arguments are `--turn-count` (default `6`),
`--provider` (`mock` by default, or `copilot`), `--seed` (default `42`),
`--output-root` (default `outputs`), and `--run-id` (otherwise generated). The
supported conversation character slugs are `sherlock`, `poirot`, `layton`, and
`kogoro`, in that order. Layton and Kogoro are manually curated candidates with
summary-only corpora, available
through the existing mock CLI and mock/Copilot conversation service. See
[Layton provenance and limitations](characters/layton/README.md) and the
[Sprint 8.3 verification report](docs/sprint_8_3_completion.md). Investigation
support remains limited to Sherlock and Poirot. See also
[Kogoro provenance and limitations](characters/kogoro/README.md) and the
[Sprint 8.4 verification report](docs/sprint_8_4_completion.md).

Copilot supports explicit fixed models and Fusion routing. Use
`--copilot-selection-mode fixed --copilot-model <model>` for a fixed request,
or `--copilot-selection-mode fusion --copilot-fusion-tier standard` for Fusion.
Fusion needs no fixed model identifier and may use different models during a
conversation. High and Max tiers are also supported. Existing callers omitting
the new options keep their prior selection behavior. See
[configuration, provenance, experimental limits, and executable Fusion example](docs/copilot_fusion.md).

## Generated artifacts

Conversation output can be selected with `--output-language en` (default) or
`--output-language it`, or `output_language="it"` in the conversation service.
English remains canonical. Italian uses one separate translation request after
the English artifacts are saved; translated text never enters agent history.
Keep scenario/topic input in English. The web form provides the same selector
and read-only links for switching between available languages. See
[translation API, artifacts, failure handling and live commands](docs/conversation_languages.md).

Web and conversation CLI runs are saved under:

```text
outputs/conversations/runs/<run-id>/
├── run.json
├── messages.jsonl
└── transcript.md
```

Optional Italian output is stored separately under
`translations/it/translation.json` and `translations/it/transcript.md`. Canonical
files are unchanged. Translate an existing run without regeneration using
`--translate-run <run-id> --output-language it`; valid translations are reused.

- `run.json` is the canonical complete validated run snapshot, including
  nested generation metadata on new messages.
- `messages.jsonl` is the canonical ordered per-turn generation trace. Each
  line contains one complete serialized message with the same nested metadata.
- `transcript.md` is the human-readable Markdown transcript, including model
  selection policy, reported per-turn models, and attribution status.

Artifacts created before generation metadata was introduced remain readable.
Current mock metadata is deterministic and mostly contains `null` values.
Copilot records available generation metadata conservatively; no cost calculation
or broader logging system exists yet. Requested model selection is distinct from
reported response attribution. Earlier fixed-request development results remain
exploratory because the account was later discovered to support only Fusion;
stored metadata does not establish controlled model selection. Fusion runs
measure the complete routed system and are rejected by the frozen fixed-model
benchmark importer.

Persistence atomically reserves each run ID with a per-run lock file, writes
through a temporary sibling directory, and publishes only after all files are
written. Existing run IDs are never intentionally overwritten. After a
successful web submission, the page displays the run ID, repository-relative
artifact directory, and each of the three artifact names and paths. It does not
provide download links.

## Testing

Because the project uses a `src/` layout, run the complete suite with:

```bash
export PYTHONPATH="$PWD/src"
python -m pytest
```

Focused web checks are also available:

```bash
python -m pytest tests/test_web_app.py -q
python -m pytest tests/test_web_startup.py -q
python -m pytest tests/test_investigation_web.py -q
python -m pytest tests/test_investigation_web_e2e.py -q
```

The current catalogue-driven Lead/Visit HTTP E2E is:

```bash
python -m pytest tests/test_investigation_web_e2e.py
```

The older framework-independent round-workflow compatibility check is:

```bash
python -m pytest tests/test_investigation_workflow_e2e.py
```

Web route tests use temporary output directories and do not write conversation
runs into the repository. Tests require no OpenAI API key, and mock
critical-path tests reject attempted network access.

## Current limitations

- Conversation execution currently supports only the local `mock` provider.
- Synthetic fixtures do not establish persona quality or recognizability.
- OpenAI-backed conversation execution is not implemented or verified.
- Conversations support Sherlock Holmes, Hercule Poirot, Professor Layton and
  Kogoro Mori. Investigations remain restricted to Sherlock and Poirot; the two
  manually curated conversation candidates have no recognizability validation.
- The technical mock pilot cannot establish persona recognizability or support
  scientific conclusions; real-provider outputs and responses from the
  pre-registered rater methodology are required before making persona-quality
  claims.
- The web interface is local and has no authentication, deployment, or run
  history browser.
- Normal application scheduling uses deterministic round-robin. There is no
  dynamic conversation manager or content-dependent speaker priority.
- Investigation has no database or persistence, CLI, live provider, human
  chat, automatic map interpretation, automatic clue generation, automatic
  lead execution, scoring beyond the supplied Demo 1–2 definitions, or
  recognizability evaluation. Its implemented web UI is local, deterministic,
  mock-only, and process-local.
- Real token usage, latency, request IDs, retries, and monetary costs are not
  collected.

## Future work

Sprint 6's offline mock investigation workflow and Sprint 7's final Lead/Visit
browser redesign are implemented and covered by offline HTTP verification.
Sprint 7 investigation architecture is closed; see the short
[closure note](notes/sprint-7-francesco.md). Sprint 8 focuses on activating
Sherlock Holmes and Hercule Poirot with a real LLM provider, using Demo 1 first.
Recognizability evaluation remains a later required scientific goal, alongside
characters three and four, pre-registration, and real experimental data.

## Repository structure

```text
project-root/
├── characters/
├── configs/
├── docs/
├── outputs/
├── prompts/
├── scripts/
├── src/multi_agent_personalities/
│   ├── agent_runtime/
│   ├── application/
│   ├── artifacts/
│   ├── cli/
│   ├── llm/
│   ├── models/
│   ├── persona_extraction/
│   ├── character_catalog.py
│   ├── pipeline.py
│   ├── simulation/
│   │   ├── participant.py
│   │   └── speaker_selector.py
│   └── web/
└── tests/
```

Generated files beneath `outputs/` are local run products and are not
guaranteed to be committed.

## Repository documentation

- [Proposal](docs/proposal.md)
- [Functional specification](docs/functional_spec.md)
- [Architecture](docs/architecture.md)
- [Data model](docs/data_model.md)
- [Evaluation plan](docs/evaluation_plan.md)
- [Distributed Information scenario design](docs/distributed_information_scenarios.md)
- [Distributed Information runtime integration](docs/distributed_information_integration.md)
- [Distributed Information qualitative findings and closure](docs/distributed_information_results.md)
- [Trait Amplification behavioral profiles (Task 1)](docs/trait_amplification_profiles.md)
- [Trait Amplification single-reply mechanism (Task 2)](docs/trait_amplification_runtime.md)
- [Trait Amplification conversation integration (Task 3)](docs/trait_amplification_integration.md)
- [Roadmap](docs/roadmap.md)
- [Sprint 4 plan](docs/sprint_4_plan.md)
- [Sprint 4 smoke test](docs/sprint_4_smoke_test.md)
- [Sprint 5 plan](docs/sprint_5_plan.md)
- [Sprint 5 completion record](docs/sprint_5_completion.md)
- [Sprint 6 completion record](docs/sprint_6_completion.md)
- [Sprint 7 plan](docs/sprint_7_plan.md)
- [Sprint 7 verification record](docs/sprint_7_completion.md)

## Historical development details

Sprint 1 established the specification and architecture. Sprint 2 completed a
deterministic local pipeline for Sherlock Holmes and Hercule Poirot: it loads
processed corpora, builds versioned prompts, validates synthetic personas,
generates deterministic mock responses, and saves persona, prompt, response,
and metadata artifacts in isolated run directories. Unit and network-free
end-to-end tests cover this flow.

The Sprint 2 pipeline remains available:

```bash
export PYTHONPATH="$PWD/src"

python scripts/run_pipeline.py \
    --character poirot \
    --provider mock \
    --message "How would you begin investigating this case?"

python scripts/run_pipeline.py \
    --character sherlock \
    --provider mock \
    --message "What should we examine first?"
```

Each invocation creates `persona.json`, `system_prompt.txt`, `response.txt`,
and `metadata.json` under `outputs/<character>/runs/<run-id>/`. These older
single-agent artifacts are distinct from the Sprint 3 and Sprint 4
conversation-run structure documented above.

The individual corpus, prompt, and provider diagnostic scripts under
`scripts/` remain useful for development. The persona and response fixtures
are synthetic and were not generated by OpenAI. The OpenAI-backed end-to-end
pipeline remains unimplemented and unverified.

## Figma and presentation links

- [Figma mockups](https://marker-oculus-50834570.figma.site/)
- [Canva presentation](https://canva.link/em2uvuw22kubcak)


### Three-persona development benchmark

Import six provenance-complete Copilot runs, inspect and approve the leakage review, collect local blind ratings, and generate descriptive analysis using the commands in the [benchmark protocol](docs/benchmark_three_personas_v1.md). No genuine ratings or model outputs are included.

## Shared and distributed scenario conversations

Conversations support the two authored scenarios alongside free-topic runs.
Select exactly three characters, a scenario, shared or distributed initial
information, and an evidence rotation. CLI discovery uses
`PYTHONPATH=src .venv/bin/python scripts/run_conversation.py --list-scenarios`.
The Conversations web form offers the same choices with English or derived
Italian output. Full evidence/allocation snapshots in `run.json` are operator-only;
shared transcripts and translation requests contain public conversation content.
See [runtime integration](docs/distributed_information_integration.md) for the API,
artifact boundaries and exact Copilot Fusion Standard smoke-test commands.

The first five-run local qualitative review is documented in
[experimental findings](docs/distributed_information_results.md). Distributed
Information is retained; Trait Amplification remains the next untested hypothesis.
