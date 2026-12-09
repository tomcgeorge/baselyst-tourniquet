"""Act: execute one authorized action, idempotently, with audit before and after.

Fail-closed: if the "action.started" audit record cannot be written, the action does not
run. Re-running a proposal that already has a result returns the stored result instead
of executing twice (crash/retry safety).
"""

from __future__ import annotations

from tourniquet.actions.base import ActionContext, ActionRegistry
from tourniquet.core.audit import AuditLog
from tourniquet.core.models import ActionProposal, ActionResult, Incident


class ActionExecutor:
    def __init__(self, actions: ActionRegistry, audit: AuditLog, identity: str = "tourniquet-agent",
                 dry_run: bool = False) -> None:
        self.actions = actions
        self.audit = audit
        self.identity = identity
        self.dry_run = dry_run

    def run(self, incident: Incident, proposal: ActionProposal) -> ActionResult:
        for r in incident.results:
            if r.proposal_id == proposal.id and not r.is_rollback:
                return r  # idempotent replay
        action, params, err = self.actions.check(proposal)
        if err or action is None or params is None:
            return ActionResult(proposal_id=proposal.id, action=proposal.action, success=False, output=err or "invalid")

        self.audit.record(self.identity, "action.started", incident.id, proposal=proposal.model_dump(mode="json"))
        ctx = ActionContext(environment=incident.alert.environment, dry_run=self.dry_run)
        try:
            result = action.execute(proposal, params, ctx)
        except Exception as exc:
            result = ActionResult(proposal_id=proposal.id, action=proposal.action, success=False,
                                  output=f"{type(exc).__name__}: {exc}")
        self.audit.record(self.identity, "action.finished", incident.id, result=result.model_dump(mode="json"))
        return result

    def rollback(self, incident: Incident, result: ActionResult) -> ActionResult | None:
        action = self.actions.get(result.action)
        if action is None or not action.reversible:
            return None
        self.audit.record(self.identity, "rollback.started", incident.id, of=result.proposal_id)
        try:
            rb = action.rollback(result, ActionContext(environment=incident.alert.environment, dry_run=self.dry_run))
        except Exception as exc:
            rb = ActionResult(proposal_id=result.proposal_id, action=result.action, success=False,
                              output=f"rollback failed: {exc}", is_rollback=True)
        if rb is not None:
            rb.is_rollback = True
            self.audit.record(self.identity, "rollback.finished", incident.id, result=rb.model_dump(mode="json"))
        return rb
