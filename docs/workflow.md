# The closed loop

`investigate → propose → authorize → act → verify → learn`

Each stage reads and writes the shared `Incident`, and each one leaves timeline and audit entries.

## 1. Investigate

- **Input:** `Alert`, an empty `EvidenceLedger`, the tool registry and the action catalog.
- The responder calls read-only tools. Every result is recorded as `ev_NNN` (sha256, secrets redacted, injection heuristics) and returned to the model wrapped in `<untrusted_evidence>`.
- It must finish by calling `submit_diagnosis` (a strict JSON schema): root cause, components, category, confidence, `evidence_ids`, hypotheses and `proposed_actions`.
- **The framework** validates citations. Unknown IDs go to `invalid_citations`, and `grounded = (valid citations ≥ 1 and invalid = 0)`.

Responders: `noop`, `baseline` (a runbook matcher), `claude:<model>`, `bedrock:`, `vertex:`, `foundry:`, `ollama:<model>`, `openai:<url>@<model>`, `scripted:demo`.

## 2. Propose

`RunbookProposer` deduplicates, rejects actions that are not in the catalog, validates params against the action's Pydantic model, and requires at least one valid citation. Rejected proposals stay on the incident with a `rejected_reason`, which is useful for grading and postmortems.

## 3. Authorize

For each viable proposal, in order:

1. Kill switch → `deny`
2. Deny rules (glob on action, service, environment, severity) → `deny`
3. Parameter bounds (for example `factor: 0.5–4`) → `deny`
4. Blast radius > max → `require_approval`
5. Strictest matching rule
6. Autonomy: `effective = min(global, environment cap, earned)`. `OBSERVE`/`SUGGEST` → no execution, `APPROVE` → human, `AUTO` → allow.

`require_approval` goes to the configured channel. An approval from the agent's own identity is rejected.

## 4. Act

Only the **first** authorized proposal executes (one change at a time). Execution is idempotent by proposal ID and audited before and after. Reversible actions return a `rollback_token`.

## 5. Verify

Checks come from the runbook's `verify:` block, or from alert labels (`metric`, `threshold`, `op`). A `Probe` (Prometheus, the sim or your own) measures them after a settle delay. No checks means not verified. On failure: roll back, then escalate.

## 6. Learn

- Trust is updated **from the verifier's verdict**, never from the model's opinion.
- `learned/<incident>/postmortem.md`: a Mermaid timeline, hypotheses, actions, verification, injection findings and cost.
- `learned/<incident>/eval_case.yaml`: the incident as a regression scenario.
- `learned/<incident>/runbook_suggestion.md`: what to add to, or fix in, the runbook.

## Terminal stages

`RESOLVED` (verified), `ESCALATED` (no safe action, denied, unverified or rolled back), `FAILED` (infrastructure error, such as the audit being unavailable).
