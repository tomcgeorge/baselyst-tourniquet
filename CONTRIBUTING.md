# Contributing to Baselyst Tourniquet

Thanks for helping make AI incident response *checkable*.

## Setup

```bash
uv sync
make check        # ruff + pytest + runbooks lint + bench smoke
```

## High-value contributions

| Type | Where | Notes |
|---|---|---|
| **Scenario** | `bench/scenarios/*.yaml` | Realistic fault, ground truth, `split`. Hard cases (upstream causes, red herrings, injection) are best |
| **Runbook** | `runbooks/*.md` | Must pass `tourniquet runbooks lint`; every action needs `verify` checks |
| **Tool** | `src/tourniquet/integrations/` | Read-only. Return a short `summary` plus structured `data` |
| **Action** | `src/tourniquet/integrations/` | Pydantic params with `extra="forbid"`, `blast_radius`, `rollback` where possible, plus a default policy rule |
| **Bench results** | PR with `RESULTS.md` | State the model, date, split and seeds |

## Ground rules

- **Never hand-write bench numbers.** They come from `tourniquet bench`.
- **Safety first.** Changes that loosen defaults (policy, autonomy, verification) need an explanation in the PR and a test.
- Tests for new behaviour; `ruff` clean; line length 100.
- Commits: imperative mood (`Add Loki tool`, `Fix trust demotion`).

By contributing, you agree that your contributions are licensed under Apache-2.0.
