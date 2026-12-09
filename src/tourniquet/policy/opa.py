"""Open Policy Agent adapter.

Run OPA with ``policies/tourniquet.rego`` loaded, then point Tourniquet at it:

    policy:
      engine: opa
      opa_url: http://localhost:8181

The Rego policy returns ``{"decision": "allow|require_approval|deny", "reasons": [...]}``.
Tourniquet still applies the autonomy cap on top, so OPA can only make things stricter
than earned trust allows. If OPA is unreachable we **fail closed** (DENY).
"""

from __future__ import annotations

import httpx

from tourniquet.core.models import ActionProposal, Autonomy, Decision, PolicyDecision
from tourniquet.policy.engine import PolicyContext, apply_autonomy


class OPAPolicyEngine:
    def __init__(self, url: str, package_path: str = "tourniquet/decision", max_autonomy: Autonomy = Autonomy.APPROVE,
                 timeout: float = 3.0) -> None:
        self.endpoint = f"{url.rstrip('/')}/v1/data/{package_path}"
        self.max_autonomy = max_autonomy
        self.timeout = timeout

    def evaluate(self, proposal: ActionProposal, ctx: PolicyContext) -> PolicyDecision:
        effective = Autonomy(min(self.max_autonomy, ctx.earned))
        payload = {
            "input": {
                "proposal": proposal.model_dump(mode="json"),
                "context": {
                    "environment": ctx.environment,
                    "service": ctx.service,
                    "earned_autonomy": int(ctx.earned),
                    "blast_radius": ctx.blast_radius,
                    "params": ctx.params,
                    "severity": ctx.severity,
                },
            }
        }
        try:
            resp = httpx.post(self.endpoint, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            result = resp.json().get("result") or {}
            decision = Decision(result.get("decision", "deny"))
            reasons = list(result.get("reasons", []))
        except Exception as exc:  # fail closed
            decision, reasons = Decision.DENY, [f"OPA unavailable, failing closed: {exc}"]
        decision = apply_autonomy(decision, effective, reasons)
        return PolicyDecision(
            proposal_id=proposal.id, decision=decision, reasons=reasons,
            autonomy=effective, blast_radius=ctx.blast_radius,
        )
