# Safety model

> Tourniquet makes an agent's actions **checkable**. It does not make an agent *safe* on its own. Your credentials, policy and action catalog decide what can go wrong.

## Principles

1. **Least privilege by construction.** The model sees read-only tools. Changes happen only through typed actions.
2. **Decisions outside the model.** Policy, approval and verification are code the model cannot negotiate with.
3. **Verify, don't trust.** Success is measured by a probe; the agent's claim counts for nothing.
4. **One change at a time.** Each change is reversible where possible and rolled back on failed verification.
5. **Fail closed.** If the audit or OPA is unavailable, nothing executes.
6. **Earned, revocable autonomy.** Autonomy comes from verified outcomes and is lost on the first failure.

## Recommended RBAC split

| Identity | Can | Cannot |
|---|---|---|
| `tourniquet-reader` (investigation) | Read logs, metrics, events, deploy history | Any write |
| `tourniquet-actor` (act stage only) | Exactly the verbs in your action catalog (for example `patch deployments/scale`, `rollout undo`) on allow-listed namespaces | Delete, exec, secrets, RBAC, cluster-scoped writes |
| Approvers (humans) | Approve or deny via CLI, Slack or API | Be the agent identity |

## Prompt injection

Logs, tickets and commit messages are attacker-reachable. Defences, in layers:

- An `<untrusted_evidence>` envelope with closing-tag neutralization, and a system prompt that treats the contents as data.
- Heuristic flags (instruction override, role hijack, fake system turns, tool markup, destructive commands, `curl | sh`, exfiltration) that are surfaced in the postmortem.
- Secret redaction before evidence reaches the model.
- **The real defence:** the model can only *propose* catalog actions, which are then validated, bounded by policy and approved. A successful injection still has to get past the policy engine.

## Before production

- [ ] Run `--dry-run` for a week and read the postmortems
- [ ] `max_autonomy: 1` (suggest) → `2` (approve); never start at `3`
- [ ] Policy has `kill_switch` wired to an on-call-reachable toggle
- [ ] The audit log is shipped off-host, and `tourniquet audit --verify` runs in CI or cron
- [ ] Verification checks exist for every runbook action
- [ ] The actor credentials are scoped to the catalog and nothing more

Report vulnerabilities: see [SECURITY.md](../SECURITY.md).
