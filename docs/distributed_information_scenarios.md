# Distributed information: Task 1

This standalone offline layer introduces initial information conditions for later
Hidden Profile inspired conversations. It makes no provider calls, changes no
prompts, and does not participate in the existing conversation or investigation
workflow. These are original development scenarios, separate from frozen
recognition benchmarks. Structural validity is not proof of logical solvability
or of an experimental Hidden Profile effect.

## Files and schema

```text
src/multi_agent_personalities/
    models/scenario.py
    scenario_information.py
    evaluation/scenario_ground_truth.py
configs/conversation/scenarios/
    public/
        missing_museum_register_v1.yaml
        apprentices_mistake_v1.yaml
    ground_truth/
        missing_museum_register_v1.yaml
        apprentices_mistake_v1.yaml
```

All models are frozen Pydantic models with extra fields forbidden; collections
are tuples and nested records are frozen too. Text is strict, stripped and
nonempty. IDs use lowercase letters/digits separated by underscores or hyphens;
identity strings are validated rather than normalized. Versions are positive
strict integers. Ordinary validated construction/loading is the supported
boundary; Pydantic's unchecked `model_construct` and `model_copy(update=...)`
are not validation APIs.

`Scenario` contains `scenario_id`, `version`, `title`, `public_background`,
`objective`, two or more `hypotheses`, `public_evidence`, and nonempty
`distributable_evidence`. Each hypothesis has `hypothesis_id` and `explanation`.
Evidence has `evidence_id`, `content`, and optional nonempty `source`. Public
and distributable IDs form one unique namespace per scenario. The public loader
rejects duplicate scenario IDs across catalogue files, even across versions;
load individual files explicitly when comparing versions.

Each distributable item is one indivisible package. Its short prose may contain
several complementary observations, documentary records or attributed statements.
Sources are fictional in-world provenance, not claims about historical events.
Content explicitly distinguishes observations from testimony. Candidate
explanations are labeled hypotheses, not facts or character instructions.

## Allocation and visibility

`InformationMode = Literal["shared", "distributed"]` is validated through
`InformationCondition`. `InformationAllocation` records scenario ID/version,
ordered participant IDs, ordered distributable evidence IDs, and ordered
`ParticipantAssignment` records. It rejects duplicate participants, unknown or
missing participant assignments, missing evidence, unknown evidence and repeated
ownership. Assignment records must follow the declared participant order.
`validate_allocation` additionally checks the full scenario identity/version and
ordered evidence snapshot when projecting information.

`explicit_allocation` accepts a mapping from every participant ID to a sequence
of evidence IDs. Mapping insertion order does not matter. `cyclic_allocation`
uses the supplied participant order and authored evidence order. Evidence at
index j belongs to participant `(j - rotation) % participant_count`. Nonnegative
integer rotations wrap modulo participant count. With three participants and
packages A/B/C, rotations 0/1/2 give A/B/C, B/C/A and C/A/B. No name, trait,
persona, random state or provider affects assignment. For unequal counts,
round-robin base bundles rotate; some participants may receive zero packages.
This is supported by the generic model, but is not the authored three-person
experimental design.

`project_information` requires a valid allocation and registered participant in
both modes. It returns `ParticipantInformation`, with common identity, objective,
hypotheses, background and public evidence. `available_evidence` contains all
distributable packages in shared mode or only owned packages in distributed
mode, always in authored order. Evidence contents and sources are identical
between conditions. The view carries no other participant's private packages,
allocation, or answer key. Consumers should combine its `public_evidence` and
`available_evidence` fields when displaying initial evidence.

```python
from multi_agent_personalities.scenario_information import (
    load_scenarios, cyclic_allocation, project_information,
)

scenario = load_scenarios()[0]
allocation = cyclic_allocation(
    scenario, ("participant_1", "participant_2", "participant_3"), rotation=1,
)
view = project_information(
    scenario, allocation,
    participant_id="participant_1", information_mode="distributed",
)
```

The full `Scenario` is orchestration input containing every private package;
only the participant projection is suitable for future agent context. Directory
name `public` means an answer-key-free scenario definition, not globally visible
evidence. These Python/file boundaries are not filesystem access controls.

## Ground-truth boundary

Runtime modules never import the evaluation answer-key module. `load_scenario`
opens only its supplied file and `load_scenarios` scans only its supplied public
directory; neither discovers adjacent answer keys. Runtime schemas reject
answer-key fields. The evaluation-only `load_ground_truth(path, scenario=...)`
is an explicit separate operation and validates identity/version, the correct
hypothesis ID, alternative hypothesis IDs, and supporting evidence references.
Correct and rejected hypotheses cannot overlap, and references cannot repeat.

`ScenarioGroundTruth` stores `correct_explanation`, `correct_hypothesis_id`,
`supporting_evidence_ids`, `evidence_rationale`, and optional alternatives with
rejection reasons. The rationale is prose; validators cannot establish that its
claims follow logically or that every individual package is insufficient.

## Manual scenario-consistency review

### The Missing Museum Register

The intended explanation is protective transfer followed by internal misrouting.
A links the missing register to emergency box R7 and intended Dry Store delivery.
B links R7 to trolley T2, ambiguous DS notation, and a Studio delivery receipt.
C locates the still-unopened R7 in the Studio and weakens the porter's dealer
identification with a courier photograph. Combined, these favor the protective
transfer explanation and checking shelf 4 before accusing the dealer or staff.
The public chronology independently weakens theft during the supervised visit.

A alone cannot locate the box or establish receipt; the note could be inaccurate
and subsequent theft remains possible. B alone has no confirmed register-to-box
link and no current location or witness correction. C alone cannot establish
what R7 contains or reconstruct why it went there. Even all three do not prove
the contents: opening the box is a recommended next action, not an observation
already available. Deliberate concealment or false documentation remain possible
but unsupported relative to the coherent transfer chain. This uncertainty is
intentional; ground truth describes the best-supported explanation rather than
a deductively certain verdict.

### The Apprentice's Mistake

The immediate mechanism is unintended overheating despite a 30 C setpoint.
The preferred complete explanation combines equipment failure, ambiguous
instructions/incomplete training, and missed safeguards after a known warning.
A documents the task card, unfamiliar controls and training gap. B links an
unchanged safe setpoint to actual 58 C exposure, reproduced defects and a plausible
cracking mechanism. C establishes the supervisor's acknowledged warning, failure
to isolate H2, and missed first-run check. Together these contradict knowing
high-heat selection and an unforeseeable accident under adequate supervision.

A alone cannot determine actual temperature, setting, damage mechanism or prior
warning. B alone strongly identifies a physical mechanism, but cannot distinguish
unforeseeable defect from known neglected risk or evaluate training/supervision;
it is insufficient for the complete causal and responsibility question. C alone
cannot establish the selected setting, physical mechanism or written instructions.
The material specialist's assessment remains an inference; latent fragility and
precise causal shares are unresolved. Ambiguity is a weakened safeguard, not
proof that Rowan selected the wrong temperature. Rowan's causal involvement does
not itself establish negligence, and the task does not prescribe one disciplinary
answer. Repair/isolation, numeric instructions, training, a hearing, and differing
restorative or disciplinary recommendations can all be discussed reasonably.

## Assumptions, limitations and Task 2 integration

The two compact scenarios target three participants and an initial six-turn
conversation, without assigning packages to fictional character stereotypes.
They offer physical/documentary analysis, witness assessment, fairness and
practical next actions without requiring disagreement. This manual review has
not been independently rated or empirically validated. Shared public information
may already make some candidates less plausible; the design does not guarantee
balanced prior beliefs, equal difficulty, evidence uptake or hidden-profile bias.
Package length and salience are not experimentally matched. Ethical recommendations
must not be scored as if the causal answer key determines a unique moral verdict.

Task 2 can resolve a scenario, record its version and evidence allocation, bind
stable experiment participant IDs to runtime character IDs, and provide only each
participant's projected view at generation time. `simulate_chat()` and its
injected `TurnReplyGenerator` are existing extension points; the speaker selector
should retain only speaker-choice responsibility. Prompt policy, explicit
public/private context formatting, conversation-history disclosure behavior,
run provenance/fingerprints, CLI/web configuration, and answer scoring remain
future work. No automatic disclosure, knowledge manager, dynamic evidence,
conversation fields or runtime integration is implemented here.

Tests cover both authored definitions and answer keys, schema rejection,
allocation integrity, counterbalance, reproducibility, generic participant
counts, projection isolation and public-loader access boundaries. Full existing
regression tests provide backward-compatibility coverage without live LLM calls.

## Task 2 runtime extension

The optional participant-view runtime boundary is now implemented separately;
see [Agent knowledge isolation](distributed_information_runtime.md). Production
scenario selection, orchestration and persistence remain deferred to Task 3.

Task 3 now provides [production runtime integration](distributed_information_integration.md)
with scenario selection, per-turn projection, source snapshots, CLI/web delivery
and derived Italian presentation.
