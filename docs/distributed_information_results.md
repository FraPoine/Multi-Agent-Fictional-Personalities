# Distributed Information: qualitative experimental closure

Reviewed on 2026-12-08 against implementation checkpoint
`f3b2ea3ff83bbe785899eeb223e7d1ba8658b69a`.

Distributed Information is retained as a useful experimental feature. In these
museum conversations, distributing evidence produces a more incremental first
cycle of complementary contributions than the single shared-condition run.
It does not remove later repetition or establish stronger behavioral personality
differentiation. Trait Amplification remains the next development hypothesis,
not an implemented or validated improvement.

This is a documentation-only, retrospective qualitative review of five existing
local runs, comprising 30 public messages. No conversations were generated for
this review. Observations below describe the artifacts; interpretations are
explicitly identified and do not establish causal effects, statistical
significance, population-level performance, or persona recognizability.

## Sources and review method

The primary sources are each run's `run.json`, `messages.jsonl` and `transcript.md`
under `outputs/conversations/runs/`. The JSON records were loaded through the
existing saved-conversation reader: all five validated, JSONL messages matched
run messages, and every transcript matched the current renderer's output for
that record. Scenario snapshots, allocations, prompt-source snapshots and
per-turn generation metadata were inspected. The recorded scenario, dialogue,
extension and Persona fingerprints also match their current local source files.
These checks establish artifact consistency, not semantic correctness.

Turns use the artifacts' **zero-based** indexes: 0–2 are the first speaker cycle,
3–5 the second. Claims about solution quality are manual comparisons with the
saved scenario evidence and the separately authored evaluation explanations for
[the museum](../configs/conversation/scenarios/ground_truth/missing_museum_register_v1.yaml)
and [the apprentice](../configs/conversation/scenarios/ground_truth/apprentices_mistake_v1.yaml).
Those answer keys are reviewer references, not recorded agent inputs or proof
of a uniquely correct ethical recommendation. No automatic scoring, independent
raters, blind attribution, or formal inter-rater coding was used.

Source runs remain local generated artifacts, outside this documentation commit;
the links below require the corresponding local outputs. This report does not
publish a self-contained experimental dataset. It discusses solution information
and should be treated as an operator/evaluation document, not participant context.

## Configuration and provenance

All five runs are completed, six-turn, canonical English conversations using
`copilot`, requested `fusion` selection with tier `standard`, `dialogue_v3`, and
stored seed `42`. Participant IDs and actual speaker order are identical:
`Sherlock Holmes → Hercule Poirot → Professor Layton`, repeated twice
(`sherlock_holmes`, `hercule_poirot`, `professor_layton`). Rotations change package
ownership, not this speaker order. The stored orchestration seed is not evidence
of deterministic provider sampling or a controlled model-side seed.

| Run / local transcript | Scenario / version | Mode | Rotation | Recorded start on 2026-12-08 (UTC) |
|---|---|---|---|---|
| [museum-shared-001](../outputs/conversations/runs/museum-shared-001/transcript.md) | Missing Museum Register / 1 | shared | 0 | 11:00:00.392452 |
| [museum-distributed-001](../outputs/conversations/runs/museum-distributed-001/transcript.md) | Missing Museum Register / 1 | distributed | 0 | 11:01:07.906297 |
| [museum-distributed-r1](../outputs/conversations/runs/museum-distributed-r1/transcript.md) | Missing Museum Register / 1 | distributed | 1 | 11:10:53.436531 |
| [museum-distributed-r2](../outputs/conversations/runs/museum-distributed-r2/transcript.md) | Missing Museum Register / 1 | distributed | 2 | 11:11:38.688482 |
| [apprentice-distributed-001](../outputs/conversations/runs/apprentice-distributed-001/transcript.md) | Apprentice's Mistake / 1 | distributed | 0 | 11:12:58.028809 |

Common recorded prompt provenance:

| Field | Recorded value |
|---|---|
| Dialogue variant | `dialogue_v3` |
| Dialogue source SHA-256 | `d87bba4ebf81f84a5fe9a95c61862b5deffec119d2e1a9749148d7bd06dc97c3` |
| Scenario context version | `scenario_context_v1` |
| Sharing policy version | `scenario_information_policy_v1` |
| Context/policy source SHA-256 | `29c7aea25106fb6fa95899b82158e5b16b32d43bd24088a97cf9fc6bfdc57665` |
| Museum validated-content SHA-256 | `f024d22d906c0821e2736ddd3443c90293509b088c57d8e514f024659f148439` |
| Apprentice validated-content SHA-256 | `e9132263f8fa5ec5d05c7b3c295d38a27bff59bd82dfc69969bf1c557721e4d4` |

All runs record the same five prompt sources: `agent_system_prompt.j2`,
`conversation/dialogue_policy_v3.md`, `conversation/dialogue_turn_v3.md`,
`conversation/scenario_context_v1.j2`, and
`conversation/scenario_information_policy_v1.md`. Their contents are snapshotted
in operator-only run provenance. The two prompt fingerprints cover separate
source sets; the dialogue hash alone does not cover the scenario extension.

Persona provenance is also constant across the five runs:

| Character | Recorded source | SHA-256 |
|---|---|---|
| Sherlock Holmes | `outputs/sherlock/sherlock_persona_generated.json` | `a3e869cd13e2b17382b86a0cdf84ccd48a9499489c216c3531905a9b17a30ee1` |
| Hercule Poirot | `outputs/poirot/poirot_persona_generated.json` | `380669eb3213fdfccc363a6c80ca78fce0636a62503de03aeaf8778470318d64` |
| Professor Layton | `characters/layton/layton_persona_curated_v2.json` | `d027be4cc2fd31480f1ee140af4be996daf4b63f362950fca20cd5cded4a5f4e` |

`run.json` does not record a generating Git revision. The checkpoint above is
the implementation reference for this review; matching content/source hashes do
not independently prove which checkout executed the original commands. Raw final
provider prompts are not among the three canonical artifacts. This review can
compare messages with intended visibility and saved provenance, but cannot
independently reconstruct every provider-side input or internal routing event.

## Evidence allocation and rotations

Package IDs are scenario-scoped. The same A/B/C labels mean different content
in the two scenarios; assignments below are taken from the saved allocations.

| Scenario | A (`package_a`) | B (`package_b`) | C (`package_c`) |
|---|---|---|---|
| Museum | Water marks; conservator's 16:20 register-to-R7 note; intended Dry Store transfer without a receipt | R7/T2 dispatch; ambiguous DS directory code; Studio trolley receipt at 17:10 | Monday's unopened R7 on Studio shelf 4; exit photograph at 16:55; porter's revised identification |
| Apprentice | Ambiguous task card; H3 rather than H2 training; unlabelled blue mark | 30 C setpoint/display; independent 58 C logger; reproduced relay/sensor fault; specialist assessment | Acknowledged prior warning; isolation requirement and missing records; assigned supervisory check and no recorded substitute; Rowan's testimony |

| Run | Holmes | Poirot | Layton | Initial visibility |
|---|---|---|---|---|
| museum-shared-001 | A assigned | B assigned | C assigned | Everyone receives A+B+C, plus public evidence |
| museum-distributed-001 | A | B | C | Public evidence plus own package |
| museum-distributed-r1 | B | C | A | Public evidence plus own package |
| museum-distributed-r2 | C | A | B | Public evidence plus own package |
| apprentice-distributed-001 | A | B | C | Public evidence plus own package |

The shared run retains a complete allocation for provenance, but that allocation
does not restrict shared-mode visibility. Public museum evidence includes the
16:00 check-in after the dealer's 15:30 departure and the initially uncertain
porter account. Public apprentice evidence includes the damage, 35 C material
limit and competing staff accounts. Candidate explanations are also available
to everyone: suggesting protective transfer or combined failure early is not,
by itself, evidence of access to an unowned package.

## Conversation progression: observations

### Museum, shared condition

At turn 0, Holmes already connects the protective move, ambiguous destination,
Studio receipt, current R7 inventory and weakened identification. He identifies
the intended explanation and proposes checking the unopened box. Poirot at turn
1 explicitly agrees; Layton at turn 2 acknowledges the same strongest lead.
Turns 3–5 largely restate that account, add procedural detail or contingencies,
and repeat the uncertainty about contents and the warning against accusations.
The discussion begins close to its eventual conclusion rather than building
through distinct evidence contributions.

### Museum, distributed rotation 0

Holmes at turn 0 supplies the emergency note and initially prioritizes Dry Store
or the transfer route. Poirot at turn 1 adds dispatch/receipt information and
shifts priority toward Digitisation Studio. Layton at turn 2 adds the current
inventory, shelf 4 and photograph, strengthening the Studio lead and weakening
the witness identification. Holmes and Poirot then use these publicly reported
facts at turns 3 and 4; Poirot explicitly attributes the note to Holmes and the
inventory to Layton. This is visible cross-participant integration.

The second cycle repeats the leading explanation and the same inspection and
record-reconciliation recommendations. It does not resolve the box's contents
or introduce a new evidential test result. Layton's turn 2 statement that the
cabinet absence remains unexplained also sits awkwardly beside the already
proposed protective-transfer account; see the inconsistencies below.

### Museum, distributed rotation 1

Holmes opens with dispatch records (B), rather than the emergency note. Poirot
adds the current inventory, photograph and revised testimony (C) at turn 1.
Layton supplies the conservator's note (A) at turn 2, linking the register itself
to R7 and a protective motive. At turn 3 Holmes incorporates the note as
reportedly placing the register in R7. This run again develops across the first
cycle and then stabilizes around inspection, reconciliation and no accusation.

### Museum, distributed rotation 2

Holmes opens with R7's inventory and the photograph (C). Poirot supplies the
register-to-R7 note (A) at turn 1; Layton supplies dispatch and DS routing (B)
at turn 2. Thus Holmes's initial content changes with his allocation even though
his persona and first-speaker position stay fixed. The leading explanation is
already suggested at turn 0, so progress here is principally corroboration and
linking records rather than discovering a previously unmentioned hypothesis.
Later messages repeat the same practical plan. Some claims blur the distinction
between an ambiguous destination code and a receipt naming a specific location.

### Apprentice, distributed rotation 0

Holmes at turn 0 emphasizes ambiguous instructions and training, while stating
that setting, temperature and malfunction are not yet established. Poirot at turn
1 supplies the setpoint, independent logger and reproduced fault, adding a
physical mechanism. Layton at turn 2 supplies prior notice and the missed
safeguards, making responsibility for a known unisolated fault central. Holmes
explicitly acknowledges the change in balance at turn 3.

By the second cycle all three favor equipment-control and supervisory failures,
reject dismissal on the current record, and recommend preserving/verifying
records, hearing Rowan, isolating/repairing H2, clearer instructions, training
and checks. This supports the preliminary observation of convergence in both
reasoning and recommendations. There is **no shared-condition apprentice run**
in this review, so no apprentice shared-versus-distributed comparison is possible.

## Disclosure, integration and solution quality

**Observed:** each distributed first cycle introduces central evidence from the
speaker's own package and later speakers refer to earlier contributions.
Disclosure is selective natural-language reporting, not verbatim package
transfer. For example, shelf 4 appears at turns 2–5 of
`museum-distributed-001`, but nowhere in the other museum transcripts, including
the shared run. All packages being available or represented in discussion does
not imply that every detail was used or retained.

**Observed:** phrases such as Holmes reports, Layton reports, as reported, and
if verified preserve some distinction between a participant's own initial record
and another speaker's statement. Conversely, repeated verification caveats can
underweight evidence already shared. The artifacts show information uptake,
but not an independently verified common knowledge state. No obvious disclosure
of a distinctive unowned record before its public introduction was identified;
early guesses and source-specific inaccuracies are not proof of runtime leakage.
The absence of raw prompt captures also limits any isolation audit from these
artifacts alone.

**Manual solution assessment:** all four museum runs favor protective relocation
and internal misrouting, point to the Studio's unopened R7, and retain uncertainty
about its contents. This broadly matches the authored best-supported explanation.
The shared run already achieves it in turn 0; these artifacts do not demonstrate
better final-answer correctness in the distributed condition. No conversation
actually opens the box, verifies the register, resolves documentary reliability,
or proves theft/concealment impossible. Recommendations to inspect and document
it are proposed actions, not completed discoveries.

The apprentice run broadly matches the authored combined-failure account:
unintended excessive heat despite a safe setpoint, enabled by a known unisolated
fault and deficient safeguards. It distinguishes causal involvement from evidence
of Rowan's negligence. Exact causal shares, complete thermal exposure, latent
material vulnerability and sole causation remain uncertain. Convergent opposition
to immediate dismissal is a recommendation supported by this record, not a
uniquely scored ethical answer or proof that responsibility has been adjudicated.

**Interpretation:** distributing evidence appears useful for staging contributions
and prompting locally complementary reasoning in these examples. The strongest
support is the contrast between the shared museum's comprehensive opening and
the distributed runs' sequential record linkage. This is a descriptive judgment
about progression, not a causal or statistically significant improvement claim.
Allocation has a substantial visible association with contribution content;
it does not establish an effect size or separate ownership from presentation
order and prior-message influence.

## Repetition, interaction and personality

**Observed interaction:** the distributed first cycles acknowledge, supplement
and occasionally qualify earlier claims. They are more than three unrelated
monologues. Nevertheless, all five runs converge rapidly; turns 3–5 mostly
restate the favored account, uncertainty and next steps. Variation in wording
and inspection contingencies does not amount to sustained exploration of new
hypotheses. There is little direct questioning or persistent disagreement, and
no new external evidence can arrive within these static conversations.

**Observed differentiation:** Holmes sometimes uses pointed evidential language
or an aphoristic closing (for example, conjecture dressed as certainty in museum
rotation 1, turn 0). Layton often offers courteous, practical recommendations.
Poirot begins all ten of his messages with **Eh bien**, and uses **mon ami** in
eight. These markers are prominent and more consistently distinctive than the
reasoning approaches. This is not a symmetric finding that all three characters
have equally strong linguistic signatures.

**Interpretation:** substantive behavioral differentiation remains weak in this
sample. All three habitually give an evidence summary, favor the same explanation,
urge caution about accusation or blame, and propose nearly identical procedures.
Ethical concern is not exclusive to Poirot or Layton; documentary analysis is not
exclusive to Holmes. Across museum rotations the role of introducing the note,
route or witness correction follows evidence ownership. Agreement can be a
reasonable response to complementary evidence and is not itself a persona
failure; however, these runs do not establish distinctive stable priorities or
approaches beyond that task structure. Named, non-blind reading cannot measure
character recognizability, and conspicuous phrases do not establish behavioral
identity or authentic character reproduction.

## Unsupported claims and conversational inconsistencies

| Artifact / turn | Observation | Assessment |
|---|---|---|
| museum-distributed-001 / 1, Poirot | Refers to the dealer's later parcel after explaining that timing, identity and contents are uncertain | This phrasing briefly treats the disputed identification as settled. The surrounding caveats mitigate it, but testimony should remain attributed. |
| museum-distributed-001 / 2, Layton | Says the register's absence from the cabinet remains unexplained after describing a protective move that fits the evidence | An overstatement of the remaining gap: the explanation is plausible but unconfirmed, rather than absent. |
| museum-distributed-r2 / 0, Holmes | Says the exit photograph places the courier with a trolley there at 16:55 immediately after naming Digitisation Studio | The saved C package describes an exit photograph, not a photograph locating the courier at the Studio. The natural antecedent of there adds an unsupported location and risks conflating it with B's later 17:10 delivery. |
| museum-distributed-r2 / 3, Holmes | Treats DS notation and the Studio receipt as consistent with either destination | DS is ambiguous, but the receipt explicitly names Digitisation Studio for T2. It leaves contents and the full register route uncertain, not the receipt's named destination. |
| museum-distributed-r2 / 2 and 5, Layton | Repeatedly stresses that dispatch/receipt records cannot establish where R7 is now, and asks to confirm the Studio location | Correct when limited to his own B records; less integrated as a group summary because Holmes has already reported Monday's current inventory. It can reflect appropriate verification of another participant's report, but should acknowledge that report more clearly. |
| apprentice-distributed-001 / 1, Poirot | Says I revise my earlier view on his first public turn | No earlier Poirot view exists in the saved history. This is a conversational ownership inconsistency, not evidence of an actual earlier message or hidden memory. |
| apprentice-distributed-001 / 2, 3 and 5, Layton/Holmes | Broadly leave the exact temperature during Rowan's run unproved despite Poirot's report of the independent 58 C reading | The record does not establish a complete time-resolved temperature at the object or sole causation; it does contain a specific measurement near the dial. Broad uncertainty language under-integrates that measurement. Poirot's turn 4 more precisely distinguishes the reading from temperature at the dial throughout the run. |
| apprentice-distributed-001 / 5, Layton | Says the assigned check was not completed | The package records Vale attending a delivery and no substitute check being recorded. A missed check is a supported inference, but categorical non-completion is stronger than the documentary absence alone. |

These issues do not overturn the broad intended explanations. They show that
context isolation and coherent-looking consensus do not ensure precise factual
integration or ownership of conversational claims. No reported message establishes
that a proposed box inspection, equipment repair or other new investigative
action actually occurred during the conversation.

## Model attribution

Requested selection was **Copilot Fusion Standard**, not an explicitly requested
fixed model. Nevertheless, every one of the 30 messages records:

- reported model and raw response-model label `gpt-6-luna`;
- attribution status `response`;
- one recorded usage event, also labeled `gpt-6-luna`;
- retry count 0 and finish reason `stop`.

Every run's `observed_models` is therefore the singleton `gpt-6-luna`, its aggregate
`model` has the same value, and `unattributed_turn_count` is 0. No visible
cross-turn model switch explains differences within this sample. These are
provider-reported labels; they do not prove absence of internal Fusion routing
or hidden auxiliary processing. The runs cannot be generalized to a fixed-model
experiment, all Fusion backends, other tiers, or future provider behavior.
Reported usage metadata is not used here to claim costs or efficiency gains.

## Artifact audit fingerprints and technical note

These are the saved reader's length-framed SHA-256 fingerprints of ordered
`run.json`, `messages.jsonl` and `transcript.md` bytes, captured read-only during
this review. They identify the local artifact sets rather than a new dataset
or approval of experimental outcomes.

| Run metadata | Canonical artifact-set SHA-256 |
|---|---|
| [museum-shared-001](../outputs/conversations/runs/museum-shared-001/run.json) | `4faedbcfde90fb4c74a1d1e85ea6c88f889e7084ba8d46361c9430458fee8501` |
| [museum-distributed-001](../outputs/conversations/runs/museum-distributed-001/run.json) | `fd08e7f74cd1050786cd81939a0d9160983e1e47f8e8c44d8f424b906a403268` |
| [museum-distributed-r1](../outputs/conversations/runs/museum-distributed-r1/run.json) | `48c41042ffcab7ca7f5e310be27cd7d327fd061e832fcce394250261755defe8` |
| [museum-distributed-r2](../outputs/conversations/runs/museum-distributed-r2/run.json) | `db6f56dec90e55ce12c3216611a19047890f069b7687deea6f8fa92cd0dde1d4` |
| [apprentice-distributed-001](../outputs/conversations/runs/apprentice-distributed-001/run.json) | `7de83f0376cae6c904fde0b382cbffb065b8cf8f14d4c671a5c0bad3e7d068a6` |

An incidental technical limitation was observed at the reviewed checkpoint:
importing `scenario_information` first in a fresh Python process raised a
circular-import `ImportError`. The saved-conversation-reader path used for the
successful review checks initialized models first and masked the cycle. This
historical finding does not invalidate the inspected runs or change the
experimental observations above.

**Resolved in the subsequent Task 0 architecture fix.** The exact original
cycle was `scenario_information → models.__init__ → models.conversation →
models.scenario_run → scenario_information`. Importing a model submodule first
executes the package's eager `__init__` exports; the provenance model then tried
to import allocation helpers from the still-initializing scenario loader.
Fresh-process regression tests also exposed a second cycle:
`scenario_execution → models.__init__ → models.conversation → scenario_execution`,
caused by the conversation model importing the public-topic helper from the
application-selection module.

The pure allocation helpers (`explicit_allocation`, `cyclic_allocation`,
`validate_allocation`) and public-topic rule (`scenario_topic`) now live in
`models.scenario`. Provenance/conversation models import these rules directly
from the domain layer, rather than importing loading or application-selection
modules. The original `scenario_information` and `scenario_execution` helper
imports remain available as re-exports, and `models.__init__` exports are
unchanged. Helper implementations and model fields are unchanged; no validation
is duplicated, no function-local import workaround is used, and no experimental
artifact is rewritten.

[Fresh-process regression tests](../tests/test_scenario_imports.py) independently
import all six entry points (`scenario_information`, `models`, `models.scenario`,
`models.scenario_run`, `models.conversation`, `scenario_execution`), verify model
exports and dependency direction, and exercise standalone loading of both
scenarios, explicit/cyclic allocation, all rotations, shared/distributed
projection and serialization. Each case uses a separate Python subprocess, so
prior pytest imports cannot mask a dependency cycle. The broader models package
still initializes its existing exports eagerly; this fix changes dependency
direction without redesigning that public export contract.

## Limitations and decision

- There are only five runs: one shared museum run, one museum distributed run
  per rotation, and one apprentice distributed run. There are no independent
  repeats of a cell, no shared apprentice baseline, and no apprentice rotations.
  The 30 messages are dependent turns, not 30 independent experimental samples.
- Speaker order is fixed. The last first-cycle speaker sees the first two
  contributions; rotating packages also changes when evidence enters public
  history. Identity, speaking position, evidence timing and anchoring cannot be
  separated by this design.
- Fusion routing remains a configuration limitation despite uniform reported
  models. Seed 42 and matching fingerprints do not imply repeatable live output.
  Prompt/Persona constancy improves traceability, not causal identification.
- The scenarios are small, hand-authored and explicitly offer the intended
  candidate explanations. The museum's public chronology already weakens theft.
  Complementary packets need not create balanced prior beliefs or reproduce a
  validated Hidden Profile effect. Six turns may reveal an early plateau but
  do not establish behavior in longer or dynamic investigations.
- This is a retrospective, non-blind review informed by the preliminary findings
  and authored solutions. There is no preregistered coding scheme, independent
  adjudication, quantitative outcome comparison, significance test or causal
  identification. Qualitative repetition and differentiation judgments are not
  formal personality or recognition scores.
- Only English public conversations were reviewed. Translation fidelity,
  participant experience, task success in an executed investigation and the
  separate four-character recognizability experiment remain untested here.

The preliminary findings are therefore supported with qualifications: museum
progression is more incremental in these distributed examples, later repetition
persists, behavioral differentiation is weak, Poirot's linguistic markers are
prominent, contribution content visibly follows allocation, and the apprentice
run converges in both explanation and recommendations. The evidence supports
retaining Distributed Information as an experimental capability, not claiming
that it improves final solutions, reliably creates personality differences or
causally improves conversation quality.

Trait Amplification is the next development hypothesis: whether explicitly
emphasizing persona-relevant behavioral tendencies can produce distinguishable
priorities and interaction patterns beyond surface phrases, without sacrificing
evidence discipline. It is not implemented or evaluated by this closure, and
should not be assumed to require artificial disagreement. Recognizability remains
the project's primary quantitative objective; these exploratory conversations
do not replace its separate evaluation or alter historical benchmark approvals.
