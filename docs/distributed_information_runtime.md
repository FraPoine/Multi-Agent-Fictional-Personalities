# Distributed information: agent knowledge isolation (Task 2)

The runtime can consume an already projected `ParticipantInformation`. This adds
initial scenario information to one generation request, independently of
`baseline_v1`, `dialogue_v2` or `dialogue_v3`. Production simulation orchestration,
application configuration and persistence remain Task 3 work.

## Runtime API and ownership

Both `agent_runtime.generate_reply()` and
`simulation.participant.generate_participant_reply()` now accept the optional
keyword `scenario_context: ParticipantInformation | None = None`. Delegation
passes it to the runtime without changing the participant's persona/provider
binding. `ConversationParticipant`, `TurnReplyGenerator`, `simulate_chat()`,
provider interfaces, message schemas and run schemas are unchanged.

The supplied view's `participant_id` must equal the generating
`Persona.character_id`. Mismatches and inputs that are not
`ParticipantInformation` fail before any provider request. Full `Scenario`,
`InformationAllocation`, dictionaries and evaluation answer keys are not
accepted as context. The runtime neither loads scenario configurations nor
imports evaluation ground truth. The caller must obtain a correctly allocated,
validated view before invoking it.

```python
from multi_agent_personalities.simulation.participant import generate_participant_reply

# participant, history, timestamp and the validated participant_view come from
# the caller. participant_view.participant_id == participant.character_id.
message = generate_participant_reply(
    participant=participant,
    scenario_context=participant_view,
    history=tuple(history),
    topic="Discuss the evidence and possible next steps.",
    run_id="scenario_development_001",
    turn_index=len(history),
    timestamp=timestamp,
    prompt_variant="dialogue_v3",
)
```

## Agent-visible information and rendering

The existing persona, topic and complete chronological natural-language history
remain in the selected dialogue prompt. The runtime then appends the separately
rendered scenario extension, separated by a blank line. No context means the
original prompt bytes exactly, without even an extra heading or newline.

`prompts/conversation/scenario_context_v1.j2` renders separate background,
objective, candidate hypothesis, public evidence and additional initial evidence
sections. Distributed additional evidence is labeled private information
initially available to the current participant; shared additional evidence is
labeled initially available to everyone. Content and optional source descriptions
are inserted verbatim from the validated view in both conditions. No allocation,
scenario/evidence/hypothesis IDs, participant ID or answer-key fields are rendered.
Empty evidence lists are explicit and absent sources do not become invented
provenance.

Only repository-owned Jinja source is compiled. Evidence, background, objectives,
hypothesis explanations and source descriptions are inserted as values and never
compiled again. Template syntax inside them stays literal. Existing history
formatting retains every prior message and its turn order; history is not
compiled as a template. The extension labels scenario sections as data, separates
candidate explanations from facts, and instructs the model to preserve the
content's observed/testimony/uncertainty distinctions. It does not infer a fact
type or independently verify testimony.

`prompts/conversation/scenario_information_policy_v1.md` is independently
versioned and character-neutral. It permits natural voluntary sharing, clarifies
that private does not mean confidential, permits questions and combining evidence,
and preserves uncertainty. Other participants' claims are conversational evidence,
not verified observations. It prohibits invented undisclosed observations and
claims of completed investigative actions. It neither requires complete disclosure
nor prescribes cooperation strategies or disagreement.

## Natural disclosure and limits

Each call includes only the current participant's permitted initial packages,
plus the full public conversation history. If Alpha reports one observation,
Beta receives that generated statement on its next turn, not Alpha's original
package or its remaining contents. Messages are neither rewritten nor supplemented
to force sharing. There is no extraction step, disclosure ledger, new knowledge
state, hidden memory or additional generation request.

This guarantees deterministic context isolation for correctly projected inputs.
It does not prove that the model will share evidence, interpret it correctly,
follow instructions, or avoid guessing unseen facts. Data labels and literal
rendering prevent template execution; they cannot guarantee resistance to model
prompt injection. The model still sees one text prompt through the existing
provider interface.

The caller remains responsible for allocation correctness and for not placing
private evidence or answers in `topic`, persona content or public history. A
`ParticipantInformation` type cannot establish that its contents came from a
particular authoritative allocation. As in Task 1, unchecked Pydantic construction
or update APIs are not supported validation boundaries. No new confidentiality
or process/filesystem security boundary is claimed.

## Independent versions and fingerprints

`agent_runtime.scenario_context` declares:

- `SCENARIO_CONTEXT_VERSION = "scenario_context_v1"`;
- `SCENARIO_POLICY_VERSION = "scenario_information_policy_v1"`;
- immutable `CONTEXT_TEMPLATES` and `INFORMATION_POLICIES` manifests;
- `scenario_context_sha256()` for the combined extension source fingerprint.

The SHA-256 input is the context-template relative path and raw file bytes,
followed by the policy relative path and raw bytes. Each byte string is prefixed
with its unsigned eight-byte big-endian length. Order is part of the format.
The context and policy can evolve independently; changing either source changes
the combined fingerprint. Unsupported version requests fail explicitly. Runtime
rendering currently uses the declared version constants.

This fingerprint covers the extension source files, not scenario data, the
resolved prompt, renderer implementation or dialogue source. Existing dialogue
source files, manifests and fingerprints are unchanged. Changing dialogue V3
does not change the extension fingerprint; changing the extension does not change
any dialogue fingerprint. No fingerprint fields are added to messages or runs in
Task 2.

## Task 3 requirements

Production integration must resolve and validate the scenario and allocation
outside the runtime, then choose the generating participant's projection on every
turn. Stable experiment IDs must be mapped explicitly to character IDs before
runtime calls; this API requires a view labeled with the generating character ID.
Do not choose evidence from persona traits or stereotypes.

Task 3 must persist both the original `prompt_variant`/`prompt_template_sha256`
and separate scenario context version, policy version and
`scenario_context_sha256()`. The original dialogue hash alone does not cover
scenario-enabled prompts. Also record scenario identity/version and an auditable
scenario-content fingerprint or snapshot, information mode, participant mapping,
evidence allocation and rotation. These are integration requirements, not newly
implemented persistence fields. Resolve/fingerprint the exact template sources
used for the run, rather than describing later edited sources as historical
provenance.

Keep the full shared generated-message history and participant-specific initial
views separate. Preserve English canonical generation and existing fixed/Fusion
model-selection metadata. `simulate_chat()` still cannot select these views: do
not wire a custom generator around its dialogue-variant restriction or disable
its provenance checks. Extend the production standard generation path and its
provenance contract deliberately in Task 3 before exposing CLI/web scenarios.

## Offline verification

Recording-provider tests inspect final provider inputs for all three dialogue
variants, shared/distributed modes and three rotations. Synthetic sentinels detect
unpermitted evidence and source leakage. A six-turn delegation harness verifies
complete ordered history and partial natural disclosure without a production
engine change. Golden final-prompt hashes were captured from Task 1 checkpoint
`5d4e747` to pin no-context behavior. Tests also cover literal template syntax,
wrong-context rejection, one generation call per reply, fixed/Fusion metadata,
unknown Fusion attribution, deterministic file-backed mocks, and independent
fingerprint sensitivity. No live LLM calls are needed.

## Task 3 production integration

The standard engine, service, CLI and Conversations web interface now resolve
participant views per turn and persist independent scenario/extension provenance.
See [Runtime integration](distributed_information_integration.md) for the final
API, captured-source rendering, artifact boundaries and live smoke-test commands.
