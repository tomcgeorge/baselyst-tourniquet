"""Authorize: the policy engine decides, a different identity approves.

The agent's identity can never approve its own proposal, and the policy file is not
writable by the agent. This is the separation that makes "self-healing" safe.
"""

from __future__ import annotations

from tourniquet.actions.base import ActionContext, ActionRegistry
from tourniquet.approvals.base import ApprovalChannel
from tourniquet.core.models import ActionProposal, Approval, Decision, Incident, PolicyDecision
from tourniquet.core.trust import TrustStore
from tourniquet.policy.engine import PolicyContext, PolicyEngine


class Authorizer:
    def __init__(self, policy: PolicyEngine, actions: ActionRegistry, trust: TrustStore,
                 approvals: ApprovalChannel, agent_identity: str = "tourniquet-agent") -> None:
        self.policy = policy
        self.actions = actions
        self.trust = trust
        self.approvals = approvals
        self.identity = agent_identity

    def run(self, incident: Incident, proposal: ActionProposal) -> tuple[PolicyDecision, Approval | None]:
        action, params, err = self.actions.check(proposal)
        if err or action is None or params is None:
            return PolicyDecision(proposal_id=proposal.id, decision=Decision.DENY,
                                  reasons=[err or "invalid proposal"]), None
        service = action.target_service(params)
        ctx = PolicyContext(
            environment=incident.alert.environment,
            service=service,
            earned=self.trust.level(proposal.action, service),
            blast_radius=action.blast_radius(params, ActionContext(environment=incident.alert.environment)),
            params=params.model_dump(),
            severity=incident.alert.severity.value,
        )
        decision = self.policy.evaluate(proposal, ctx)
        if decision.decision != Decision.REQUIRE_APPROVAL:
            return decision, None

        approval = self.approvals.request(incident, proposal, decision)
        if approval.approved and approval.approver == self.identity:
            approval = approval.model_copy(update={
                "approved": False, "comment": "self-approval rejected: approver must differ from the agent identity"})
        return decision, approval
