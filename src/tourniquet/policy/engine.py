"""Policy evaluation.

Order of evaluation (first match that ends evaluation wins):

1. Kill switch on         → DENY everything.
2. Matching ``deny`` rule → DENY.
3. Parameter bounds hit   → DENY.
4. Blast radius too large → REQUIRE_APPROVAL.
5. Strictest matching rule (deny > require_approval > allow), else ``default_decision``.
6. Autonomy cap: ``min(global cap, environment cap, earned trust)`` can only make the
   decision *stricter*, never looser.

The policy file lives outside the agent's identity: the agent can read it, never write it.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel, Field

from tourniquet.core.models import ActionProposal, Autonomy, Decision, PolicyDecision

_STRICTNESS = {Decision.ALLOW: 0, Decision.REQUIRE_APPROVAL: 1, Decision.DENY: 2}


@dataclass
class PolicyContext:
    environment: str
    service: str
    earned: Autonomy = Autonomy.APPROVE
    blast_radius: int = 1
    params: dict[str, Any] = field(default_factory=dict)
    severity: str = "sev2"


class PolicyEngine(Protocol):
    def evaluate(self, proposal: ActionProposal, ctx: PolicyContext) -> PolicyDecision: ...


class Bound(BaseModel):
    min: float | None = None
    max: float | None = None


class Rule(BaseModel):
    match: dict[str, str] = Field(default_factory=dict)  # keys: action, service, environment, severity (globs)
    decision: Decision
    bounds: dict[str, Bound] = Field(default_factory=dict)
    reason: str = ""

    def matches(self, proposal: ActionProposal, ctx: PolicyContext) -> bool:
        fields = {
            "action": proposal.action,
            "service": ctx.service,
            "environment": ctx.environment,
            "severity": ctx.severity,
        }
        return all(fnmatch.fnmatch(fields.get(k, ""), pattern) for k, pattern in self.match.items())


class EnvironmentPolicy(BaseModel):
    max_autonomy: Autonomy = Autonomy.APPROVE


class PolicyDocument(BaseModel):
    version: int = 1
    kill_switch: bool = False
    max_autonomy: Autonomy = Autonomy.AUTO
    default_decision: Decision = Decision.REQUIRE_APPROVAL
    max_blast_radius: int = 10
    environments: dict[str, EnvironmentPolicy] = Field(default_factory=dict)
    rules: list[Rule] = Field(default_factory=list)


def apply_autonomy(decision: Decision, effective: Autonomy, reasons: list[str]) -> Decision:
    """Tighten a decision according to the effective autonomy level."""
    if decision == Decision.DENY:
        return decision
    if effective <= Autonomy.SUGGEST:
        reasons.append(f"autonomy {effective.name}: proposal recorded for a human to run; not executed")
        return Decision.DENY
    if effective == Autonomy.APPROVE and decision == Decision.ALLOW:
        reasons.append("autonomy APPROVE: a human must approve before execution")
        return Decision.REQUIRE_APPROVAL
    return decision


class BuiltinPolicyEngine:
    """A small YAML policy engine with no dependencies. Use OPA for anything bigger."""

    def __init__(self, doc: PolicyDocument) -> None:
        self.doc = doc

    @classmethod
    def from_file(cls, path: str | Path) -> BuiltinPolicyEngine:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return cls(PolicyDocument(**raw))

    def effective_autonomy(self, ctx: PolicyContext) -> Autonomy:
        env = self.doc.environments.get(ctx.environment)
        env_cap = env.max_autonomy if env else Autonomy.APPROVE
        return Autonomy(min(self.doc.max_autonomy, env_cap, ctx.earned))

    def evaluate(self, proposal: ActionProposal, ctx: PolicyContext) -> PolicyDecision:
        reasons: list[str] = []
        effective = self.effective_autonomy(ctx)

        def done(decision: Decision) -> PolicyDecision:
            return PolicyDecision(
                proposal_id=proposal.id,
                decision=decision,
                reasons=reasons,
                autonomy=effective,
                blast_radius=ctx.blast_radius,
            )

        if self.doc.kill_switch:
            reasons.append("kill switch is ON: all autonomous actions are blocked")
            return done(Decision.DENY)

        matching = [r for r in self.doc.rules if r.matches(proposal, ctx)]
        for r in matching:
            if r.decision == Decision.DENY:
                reasons.append(r.reason or f"denied by rule {r.match}")
                return done(Decision.DENY)

        for r in matching:
            for param, bound in r.bounds.items():
                value = ctx.params.get(param)
                if value is None:
                    continue
                if (bound.min is not None and value < bound.min) or (bound.max is not None and value > bound.max):
                    reasons.append(f"param {param}={value} outside bounds [{bound.min}, {bound.max}]")
                    return done(Decision.DENY)

        decision = max((r.decision for r in matching), key=_STRICTNESS.__getitem__, default=self.doc.default_decision)
        reasons.append(
            f"rule decision: {decision.value}" if matching else f"no rule matched; default {decision.value}"
        )

        if ctx.blast_radius > self.doc.max_blast_radius and decision == Decision.ALLOW:
            reasons.append(f"blast radius {ctx.blast_radius} > {self.doc.max_blast_radius}")
            decision = Decision.REQUIRE_APPROVAL

        return done(apply_autonomy(decision, effective, reasons))
