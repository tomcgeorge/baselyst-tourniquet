---
name: write-runbook
description: Write or update a Baselyst Tourniquet runbook-as-code (Markdown with typed YAML frontmatter) from a postmortem, an incident timeline or a description of a failure mode. Use when the user asks to create, fix or generate a runbook.
---

# Write a Tourniquet runbook

Runbooks live in `runbooks/*.md`. Each one has YAML frontmatter that machines run and Markdown that humans read.

```markdown
---
id: rb-<kebab-name>
title: <Human title>
services: ["*"]                # or specific services
symptoms: [error_rate_high, latency_high]
severity: [sev1, sev2, sev3]
category: bad_deploy           # bad_deploy | dependency | capacity | resource_leak | config | certificate …
owner: platform-team
signals:                       # read-only checks that confirm this runbook applies
  - tool: get_recent_deploys
    args: {service: "{{service}}"}
    expect: "deployed ([0-9]|[1-5][0-9]) minutes ago"
actions:                       # only actions from the catalog
  - action: rollback_release
    params: {service: "{{service}}"}
    when: A release landed shortly before the symptoms
verify:                        # how the system proves recovery
  - name: error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 120
rollback: auto                 # auto | manual | none
---

# <Title>

## When this applies
## Diagnosis steps
## Remediation
## Verification
## Escalate when
```

Rules:

1. Every action must exist in the catalog (`tourniquet runbooks list` shows the actions in use). Never invent shell commands.
2. Every action needs at least one `verify` check. A fix without a check is not a fix.
3. Signals are read-only tools; `expect` is a regex over the tool's summary.
4. Prefer reversible actions. If the only fix is irreversible, set `rollback: manual` and say so under *Escalate when*.
5. Finish by running `tourniquet runbooks lint` and fixing every problem it reports.
