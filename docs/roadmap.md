# Roadmap

## Conversation development checkpoint — 2026-12-11

Distributed Information Tasks 1–3 are implemented: immutable scenarios,
participant-specific context, standard-engine orchestration, source/allocation
provenance, CLI/web selection and derived Italian presentation. Task 4 documents
a retrospective review of five existing local Copilot Fusion Standard runs;
see [qualitative findings and closure](distributed_information_results.md).
The review supports retaining Distributed Information as an experimental feature,
while later repetition and weak behavioral differentiation remain unresolved.
There is no causal or statistical improvement claim, and the apprentice scenario
has no shared-condition comparison.

Trait Amplification Task 1 is complete: three immutable, source-validated
behavioral profiles define twelve conditional tendencies for Holmes, Poirot and
Layton, with offline loading, regression tests and an operator evidence record.
See [behavioral profile design](trait_amplification_profiles.md).
Task 2 adds an optional typed profile at the single-reply/delegation boundary,
operational-field-only rendering, independent template/content fingerprints and
offline compatibility/isolation tests. See [runtime mechanism](trait_amplification_runtime.md).
Task 3 integrates explicit off/behavioral_v1 selection, exact captured Persona
binding, speaker-specific profile delivery, immutable prompt snapshots and
backward-compatible operator provenance into the standard service/engine,
persistence, CLI and Conversations web interface. See
[conversation integration](trait_amplification_integration.md).
Amplification remains off by default, requires authored profiles for every
participant and rejects application-level synthetic Mock inputs. The frozen
recognition benchmark explicitly excludes amplified runs. No improvement has
been demonstrated; Task 4 controlled comparisons and behavioral review remain
future work. No live experiment was executed for this integration.
Later controlled comparisons should distinguish behavioral priorities from
linguistic markers while preserving evidence discipline. Recognizability
remains the primary quantitative evaluation goal; historical recognition
benchmarks and their approvals are unchanged. The sprint sections below retain
their historical scope; conversation-provider progress does not establish a live
investigation workflow or complete the final recognizability study.

## Sprint 7 demo-case integration — complete

Three English demos now exercise rich static content, authoritative disclosure,
gates, state, explicit interactions, time-code references, and local images.
Explicit resource consultation and the complete public/private conclusion flow
for Demos 1–2 are implemented. Spoiler files remain outside the gameplay
loader and are opened only at their permitted phases. Demo 3 uses its authored
terminal outcome. The long user-owned Sherlock case remains out of scope.

The target for the first usable release is August 7, 2026. The final course deadline is in September; no exact date is currently documented.

## Sprint 1

Architecture, specification, evaluation design, repository structure, and initial corpus work.

## Sprint 2

Completed deterministic mock pipeline from processed corpus to validated
persona to one saved synthetic response for Sherlock Holmes and Hercule
Poirot.

## Sprint 3

- Completed multi-agent round-robin simulation with explicit per-run history.
- Completed atomic conversation persistence with a Markdown transcript,
  canonical JSON, and structured JSONL messages.
- Completed local CLI for saved, deterministic synthetic mock conversations.
- OpenAI provider implementation and live verification remain pending.

## Sprint 4

- Completed the minimal local web interface over the existing mock
  conversation pipeline without replacing the CLI.
- Added Sherlock Holmes and Hercule Poirot configuration, deterministic local
  mock execution, ordered transcript display, and run and artifact details.
- Added visible validation and safe error states, loading feedback, responsive
  styling, route tests, and startup-command tests.
- Documented and smoke-tested dependency installation, local startup,
  conversation execution, and artifact inspection. See the
  [Sprint 4 completion record](sprint_4_completion.md).
- OpenAI-backed conversation execution remains pending, and persona evaluation
  remains future work.

## Sprint 5

- Completed realignment of the two final goals and active documentation.
- Generalized configuration and application boundaries for a configurable
  participant sequence of at least two, without adding a character.
- Isolated deterministic round-robin speaker choice behind `SpeakerSelector`
  and `RoundRobinSelector`; leave a dynamic manager for later.
- Introduced `GenerationResult` and deterministic offline generation metadata.
- Modeled investigation sessions, clues, analyses, evidence, hypotheses,
  decisions, final theories, and partial session states without orchestration.
- Completed the offline regression with 410 passing tests. See the
  [Sprint 5 completion record](sprint_5_completion.md).

The previously implemented two-character mock pilot remains technical
foundation. Sprint 5 requires no API key, network access, live provider, real
token/cost collection, genuine human response, LLM-judge panel, real pilot, or
real investigation game.

## Sprint 6 — Mock investigation workflow

- Completed and verified deterministic offline orchestration over the Sprint 5
  models, including two rounds, immutable clue visibility, structured analyses,
  round-robin discussions, decisions, pauses, and explicit finalization.
- Delivered no investigation persistence, UI, live provider, automatic clue or
  action execution, scoring, or investigation-output recognizability study.
- See the [Sprint 6 completion record](sprint_6_completion.md).

### Sprint 6 Lead/Visit redesign

- Replaced the authoritative round state machine with persistent semantic
  leads, chronological visits, global explicit information disclosure, and
  repeatable bounded conversation segments.
- Made analyses, hypotheses, and decisions optional and non-gating.
- Added explicit Lead/Visit finalization and deterministic semantic mock tasks.
- Isolated remaining round implementation as private historical compatibility
  code. See the [redesign completion record](sprint_6_redesign_completion.md).

## Sprint 7 — Investigation web UI (closed)

- The catalogue-backed deterministic mock UI now uses the authoritative
  Lead/Visit model end to end: lobby, Case Opening, semantic leads, new visits
  and revisits, information disclosure, repeatable discussions, resources,
  explicit finalization, and a completed read-only archive.
- All three supplied English demos remain integrated and visible. Only Demo 1
  is launchable in the normal UI. Demo 2/3 are intentionally deferred for
  refinement after the real agents work; explicit `include_deferred_cases=True`
  enables development/test launches independently of compatibility fixtures.
  The integrated architecture supports
  authored interactions and accounting, verified resource consultation,
  official questions/scoring/solutions for Demos 1–2, and Demo 3's exclusive
  authored-outcome path. Synthetic cases remain explicit compatibility data.
- Task 4 removed the original round routes, presentation helpers, dead styles,
  and obsolete HTTP tests. Private round application/model compatibility code
  remains deliberately outside the web contract.
- Full HTTP workflow, interleaved-session isolation, investigation, and
  repository regressions pass offline. The investigation path writes no
  artifacts and process restart discards state. See the historical
  [original verification record](sprint_7_completion.md) and final
  [redesign completion record](sprint_7_redesign_completion.md).

## Sprint 8 — Live Sherlock and Poirot agents

- Activate Sherlock Holmes and Hercule Poirot with a real LLM provider,
  using Demo 1 as the first integration target.
- Refine deferred Demo 2/3 after the live two-agent runtime works.
- Recognizability evaluation remains a later required project goal: generalize
  the evaluation design after the runtime exists and the character set expands.

Sprint 7's final scope decision is recorded in the short
[closure note](../notes/sprint-7-francesco.md).

## Case catalogue integration

- Task 1 establishes frozen `CaseDefinition` / `CaseLeadDefinition` models, a
  deterministic local YAML loader with two synthetic cases, and stable
  `InvestigationSession.case_id` provenance with an immutable opening snapshot.
- Task 2 adds London-address and Carlton-interior normalization, case-aware
  semantic lead resolution, runtime lead provenance, and explicit
  no-implicit-revisit web behavior.
- Task 3 adds a shared validated local resource catalogue, explicit ordered
  case resource references, multiple-map presentation, missing-asset
  placeholders, and initially hidden handouts.
- Task 4 makes catalogue selection and physical lead references the normal web
  flow; Task 5 aligns the server-rendered lobby, lead rail, editorial message
  stream, resource toolbar/drawer, and responsive controls with the Figma Make.
- Task 6 closes the synthetic offline integration with cross-case, atomicity,
  startup, and full-suite verification plus documentation. See the
  [case-catalogue completion record](sprint_7_case_catalogue_completion.md).
- The structure is ready for later lawful user-provided material. Only the
  three supplied English demos are integrated. `The Demise of a Teetotaller`
  is not integrated.

## Sprint 9 — Complete offline system

- Integrate and regress the complete offline conversation, investigation, and
  evaluation system.

## Later live-provider and experimental work

- Integrate and verify a real configurable LLM provider.
- Collect real provider metadata and add cost calculation where supported.
- Finalize and implement characters three and four.
- Pre-register the final human-versus-LLM-judge methodology, sample size,
  candidate design, chance baseline, and analysis.
- Generate real experimental material, collect the chosen ratings, and report
  scientifically interpretable recognizability results.
- Integrate a live provider only after the complete offline system.
- Add investigation persistence and run moderated real investigation sessions.

## Presentation sprint

Run and report the pre-registered four-character evaluation using the selected
rater methodology, including confidence intervals, limitations, and the final
presentation.
