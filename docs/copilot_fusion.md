# Explicit Copilot model selection

Conversations support explicit `fixed` and `fusion` selection using the existing
`CopilotProvider`. Investigation configuration is unchanged.

## SDK compatibility

The dependency remains `github-copilot-sdk==1.0.32`, following the preliminary
upgrade in `3aa0d7201e46a6ffd5c266e976f8f5b20cdcabc2`. Installed 1.0.32 exposes
`CapiSessionOptions.fusion_tier`, with `standard`, `high`, and `max` tiers. The
adapter uses `model="fusion", capi={"fusion_tier": "standard"}` on session creation.

References: [1.0.32 README](https://github.com/microsoft/copilot-sdk/blob/v1.0.32/python/README.md),
[1.0.32 client source](https://github.com/microsoft/copilot-sdk/blob/v1.0.32/python/copilot/client.py),
[published 1.0.32 documentation](https://pypi.org/project/github-copilot-sdk/1.0.32/).
The current upstream main branch describes a different API. SDK 1.0.26 lacks
the explicit tier option; this integration does not claim that 1.0.32 is the
earliest supporting release.

Offline tests use autospecced SDK sessions and deterministic providers. Each
generation still owns one temporary directory, client and session, with tools,
configuration discovery, custom agents, and infinite sessions disabled. The
adapter adds no retries or generation calls. SDK/provider-internal work and
retries are outside its control. No live call was made for this integration.
Account eligibility, authentication, runtime availability, and live Fusion
event behavior require the owner's smoke test.

## Configuration API

`run_conversation()` adds two optional arguments alongside `copilot_model`:

| Request | `copilot_selection_mode` | `copilot_model` | `copilot_fusion_tier` |
| --- | --- | --- | --- |
| Explicit fixed model | `"fixed"` | Required model identifier | Omit |
| Explicit Fusion | `"fusion"` | Omit (or `"fusion"`) | Omit for Standard, or `"standard"`, `"high"`, `"max"` |
| Existing fixed caller | Omit | Model identifier | Omit |
| Legacy SDK default | Omit | Omit | Omit |

These options require `provider="copilot"`. Omitted selection and model preserve
SDK-default behavior, with no claimed fixed-selection policy. Explicit fixed
mode requires a model. Routing identifiers (`fusion`, `auto`, and deprecated
HydraFusion names) cannot masquerade as fixed models. Fixed model plus Fusion
mode, a tier outside Fusion mode, or an unknown tier fails before generation.
Fixed requests never fall back to Fusion.

The immutable validated `ModelSelection` representation is:

```json
{"mode": "fusion", "requested_model": "fusion", "fusion_tier": "standard"}
```

Fixed mode contains `mode="fixed"`, the concrete requested model and
`fusion_tier=null`. The provider accepts equivalent
`CopilotProvider(model="m", selection_mode="fixed")` and
`CopilotProvider(selection_mode="fusion", fusion_tier="standard")` options.
The existing private `_copilot_provider_factory` test seam still receives only
the positional model for fixed/default requests. Fusion receives positional
`"fusion"` plus `selection_mode="fusion"` and `fusion_tier=<tier>`.

## First live smoke test

From the repository root with the existing authenticated Copilot account:

```bash
PYTHONPATH=src .venv/bin/python scripts/run_conversation.py \
  --characters sherlock poirot layton \
  --topic "How should investigators weigh conflicting testimony?" \
  --turn-count 6 --provider copilot --prompt-variant dialogue_v3 \
  --copilot-selection-mode fusion --copilot-fusion-tier standard \
  --output-root outputs
```

This command makes live calls and writes a uniquely identified run. It was not
executed during implementation. A fresh SDK installation may need its pinned
runtime downloaded with `.venv/bin/python -m copilot download-runtime`; the SDK
also supports lazy runtime provisioning. Offline tests do not establish live
runtime or account compatibility.

The web conversation form offers **Fixed model** and **Copilot Fusion**. Fusion
disables the fixed-model input and permits Standard, High or Max. Server-side
validation enforces the same policy with JavaScript disabled. The completed
transcript shows the policy, model summary, and each reported response model.

## Complete executable Python example

Save as a Python file and run from the repository root using
`PYTHONPATH=src .venv/bin/python <file.py>`. This makes six live generation calls
using the configured generated Sherlock/Poirot and curated Professor Layton
personas:

```python
from pathlib import Path

from multi_agent_personalities.application import run_conversation


def main() -> None:
    result = run_conversation(
        character_slugs=["sherlock", "poirot", "layton"],
        topic="How should investigators weigh conflicting testimony?",
        turn_count=6,
        prompt_variant="dialogue_v3",
        provider="copilot",
        copilot_selection_mode="fusion",
        copilot_fusion_tier="standard",
        seed=42,
        output_root=Path("outputs"),
    )
    print(f"Run: {result.run_id}")
    print(f"Requested policy: {result.run.model_selection}")
    print(f"Reported response models: {result.run.observed_models}")
    print(f"Unattributed turns: {result.run.unattributed_turn_count}")
    print(f"Transcript: {result.transcript_path}")


if __name__ == "__main__":
    main()
```

## Provenance and artifacts

Requested policy is separate from response attribution. New generation metadata
has optional `model_selection`, `model_attribution`, `response_api_call_id`, `response_model_label`,
`response_fusion`, and ordered `usage_events`. Each allowlisted usage record
retains SDK `model`, optional `response_model`, API-call/service-request IDs,
input/output counts, and small Fusion label records (source/synthetic model,
phase kind and role). Raw telemetry, credentials, authentication tokens, and
internal reasoning are never copied.

`response_model_label` preserves the raw response label, including a routing
identifier or a label involved in conflicting evidence. It is not necessarily
an attributed concrete model; that is represented by `model` and its status.

Attribution uses concrete response `model` or response Fusion `source_model`
(`response` or `response_fusion`). Otherwise, usage can attribute the response
only through an exact `api_call_id` match with agreeing linked concrete labels
(`usage_api_call`). Conflicting direct/linked evidence, unlinked usage, or
unresolved Fusion labels yield `model=null` and `ambiguous`. No evidence yields
`missing`. The final usage event, or even a sole unlinked event, is insufficient.
Routing identifiers and an event's Fusion synthetic-model label are not concrete
response identities. SDK evidence does not independently verify which models
ran or enumerate all internal auxiliary work.

Only main-agent usage is collected, preserving the existing exclusion of events
with an `agent_id`. Input/output counters are summed independently only when
every collected event supplies that counter; missing values never yield partial
totals. Completion reason uses the linked response call. Response-level
service-request ID takes precedence over a linked usage ID. Latency is reported
only for a single collected and linked call. No costs are inferred.

Fixed requests reject contradictory response or usage evidence, including early
events and `response_model` mismatches. Missing attribution stays explicit.
The compatibility `Message.model` field retains the configured fixed label when
response attribution is absent. This is not independently verified model
identity; the transcript labels it as unverified. For explicit fixed or Fusion
policies, `ConversationRun.model` is concrete only when every turn is attributed
to that same model; mixed or unknown attribution yields `null`. Fixed messages
must still have uniform compatibility labels matching the requested model.

Fusion requires a uniform Copilot selection policy and tier on all participants
and messages while permitting different or unknown response models across turns.
`Message.model` mirrors only attributed response identity. The Fusion run `model`
is concrete only when every turn is attributed to the same model; mixed or unknown
attribution yields `null`. `configured_model` is `"fusion"`.

`run.json` retains the selection policy, distinct response `observed_models`
in first-observed order, `unattributed_turn_count`, and full messages.
`messages.jsonl` retains identical per-message provenance. `transcript.md` shows
requested mode/tier, response-model summary, per-turn model/status, and ordered
usage-model labels. Response-model summaries exclude auxiliary and unlinked
usage. Atomic persistence is unchanged. Historical artifacts still load; absent
policy/attribution/event/summary fields remain unrecorded (`null`). They are not
inferred from old model labels, and existing artifacts are not rewritten.

## Experimental interpretation

Previous development runs requested a fixed model on an account later discovered
to support only Fusion. Their stored metadata remains historical evidence, not
proof of controlled model selection. Previous results remain exploratory.
Existing configs, runs, public trials, answer keys, responses, and approval
records are unchanged.

Fusion comparisons measure the complete routed system. They do not isolate
prompt effects while holding the underlying model constant. The frozen
fixed-model benchmark importer explicitly rejects Fusion, even if every response
happens to report its configured model. A future Fusion benchmark needs its own
explicit experimental configuration; none is introduced here.

New fixed-policy runs with missing response attribution have `run.model=null`
and cannot satisfy the frozen importer's required model equality. Historical
artifacts keep their original interpretation and validation rules; no new
attribution is assigned to them.
