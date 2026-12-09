# Architecture

Tourniquet is a small engine (`tourniquet.engine.Tourniquet`) that drives six swappable stages over an `Incident` object. Everything the engine does is written to a hash-chained audit log, and every piece of evidence lives in a per-incident ledger.

## Core objects (`tourniquet.core.models`)

| Object | Role |
|---|---|
| `Alert` | Normalized input: title, service, severity, symptoms, labels (from Alertmanager, PagerDuty, the CLI or MCP) |
| `Evidence` | One tool result: `ev_NNN`, tool, args, summary, data, `sha256`, `injection_flags` |
| `Diagnosis` | Root cause, components, category, confidence, cited `evidence_ids`, hypotheses. The **framework** sets `grounded` and `invalid_citations` |
| `ActionProposal` | A typed action plus params, rationale, citations, runbook; `rejected_reason` if invalid |
| `PolicyDecision` | `allow` / `require_approval` / `deny`, with reasons and the effective autonomy |
| `ActionResult` | Success, message, `rollback_token`, `is_rollback` |
| `Verification` | List of `CheckResult` (measured by a probe) and `passed` |
| `Incident` | All of the above, plus a timeline, usage and cost, `stage`, and learn artifacts |

## Components

```mermaid
flowchart TB
  subgraph core
    M[models] --- LED[EvidenceLedger]
    M --- AUD[AuditLog]
    M --- TR[TrustStore]
    M --- ST[StateStore]
  end
  subgraph stages
    INV[Investigator] --> PRO[Proposer] --> AUTH[Authorizer] --> EXE[ActionExecutor] --> VER[Verifier] --> LRN[Learner]
  end
  INV --> TOOLS[ToolRegistry]
  PRO --> ACTS[ActionRegistry]
  EXE --> ACTS
  AUTH --> POL[PolicyEngine]
  AUTH --> APR[ApprovalChannel]
  VER --> PRB[Probe]
  INV --> LLM[LLMProvider]
```

### Extension points

| Protocol / ABC | Module | Implement to… |
|---|---|---|
| `Tool` | `tourniquet.tools.base` | Add a read-only evidence source |
| `Action` | `tourniquet.actions.base` | Add a typed, validated change (with optional rollback) |
| `Probe` | `tourniquet.stages.verify` | Measure recovery from your telemetry |
| `PolicyEngine` | `tourniquet.policy.engine` | Plug in a different policy backend |
| `ApprovalChannel` | `tourniquet.approvals.base` | Route approvals to Teams, Jira, etc. |
| `LLMProvider` | `tourniquet.llm.base` | Add a model provider |
| `InvestigatorStage` … `LearnerStage` | `tourniquet.stages.base` | Replace a whole stage |
| `StateStore` | `tourniquet.core.state` | Persist incidents somewhere other than files |

Tools and actions can also be registered through the `tourniquet.tools` / `tourniquet.actions` entry-point groups (see [extending.md](extending.md)).

## Failure semantics

- **Audit unavailable** → `AuditUnavailableError` → incident `FAILED`, nothing executes.
- **LLM refusal or error** → incident escalates with the partial timeline.
- **Policy engine unreachable (OPA)** → `deny`.
- **Verification has no checks** → not verified.
- **Verification fails** → roll back (if reversible), demote trust, escalate.

## Deployment shapes

| Shape | Entry point |
|---|---|
| CLI one-shot | `tourniquet run --alert alert.json` / `tourniquet investigate --alert alert.json` (read-only) |
| Webhook service | `tourniquet serve` (FastAPI: `/webhooks/alertmanager`, `/webhooks/pagerduty`, `/approvals/...`) |
| MCP server | `tourniquet mcp serve` (read and propose only) |
| Library | `tourniquet.factory.assemble(...)` |
