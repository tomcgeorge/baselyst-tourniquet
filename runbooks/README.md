# Runbooks

Runbook-as-code: Markdown for humans, typed YAML frontmatter for machines. The schema is in
[`src/tourniquet/runbooks/schema.py`](../src/tourniquet/runbooks/schema.py), and an annotated
template is in the [`write-runbook` skill](../integrations/claude-code/skills/write-runbook/SKILL.md).
Check yours with `tourniquet runbooks lint`.

| Field | Purpose |
|---|---|
| `symptoms` | Retrieval keys matched against alert symptoms |
| `signals` | Read-only checks that confirm the runbook applies (`expect` is a regex over tool output) |
| `actions` | Typed remediation from the action catalog: the only things that can ever execute |
| `verify` | Checks the **independent verifier** uses to decide recovery. No checks = recovery can't be proven |
| `rollback` | `auto` (undo on failed verification), `manual` or `none` |

Lint with `tourniquet runbooks lint`.
