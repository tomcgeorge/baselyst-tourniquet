"""Runbook schema.

A runbook is a Markdown file with YAML frontmatter:

```markdown
---
id: rb-bad-deploy
title: Error spike after a deployment
symptoms: [error_rate_high]
signals:                       # read-only checks that confirm this runbook applies
  - tool: get_recent_deploys
    args: {service: "{{service}}"}
    expect: "minutes_ago"
actions:                       # typed remediation, validated against the action catalog
  - action: rollback_release
    params: {service: "{{service}}"}
    when: A deploy landed shortly before the error spike
verify:                        # how the *independent* verifier decides recovery
  - name: error rate under SLO
    metric: error_rate
    op: "<"
    threshold: 0.02
---
Human-readable steps go here.
```
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

_TEMPLATE = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def render(value: Any, variables: dict[str, str]) -> Any:
    """Substitute ``{{var}}`` placeholders recursively."""
    if isinstance(value, str):
        return _TEMPLATE.sub(lambda m: variables.get(m.group(1), m.group(0)), value)
    if isinstance(value, dict):
        return {k: render(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, variables) for v in value]
    return value


class RunbookSignal(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    expect: str | None = None  # regex that, if found in the tool output, supports this runbook


class RunbookAction(BaseModel):
    action: str
    params: dict[str, Any] = Field(default_factory=dict)
    when: str = ""


class VerifyCheck(BaseModel):
    name: str
    metric: str | None = None  # backend-neutral metric name (sim, or mapped by the probe)
    promql: str | None = None  # used by the Prometheus probe when present
    service: str = "{{service}}"
    op: Literal["<", "<=", ">", ">=", "=="] = "<"
    threshold: float
    wait_seconds: int = 0
    retries: int = 3

    def evaluate(self, observed: float) -> bool:
        return {
            "<": observed < self.threshold,
            "<=": observed <= self.threshold,
            ">": observed > self.threshold,
            ">=": observed >= self.threshold,
            "==": observed == self.threshold,
        }[self.op]


class Runbook(BaseModel):
    id: str
    title: str
    services: list[str] = Field(default_factory=lambda: ["*"])
    symptoms: list[str] = Field(default_factory=list)
    severity: list[str] = Field(default_factory=list)
    category: str = "unknown"
    signals: list[RunbookSignal] = Field(default_factory=list)
    actions: list[RunbookAction] = Field(default_factory=list)
    verify: list[VerifyCheck] = Field(default_factory=list)
    rollback: Literal["auto", "manual", "none"] = "auto"
    owner: str | None = None
    body: str = ""
    path: str | None = None

    def applies_to(self, service: str) -> bool:
        return any(s == "*" or s == service for s in self.services)

    def rendered_verify(self, variables: dict[str, str]) -> list[VerifyCheck]:
        return [VerifyCheck(**render(c.model_dump(), variables)) for c in self.verify]
