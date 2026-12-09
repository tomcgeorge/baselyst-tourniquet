"""The closed loop.

    investigate → propose → authorize → act → verify → learn

``Tourniquet`` wires six swappable stages together, persists the incident after every
transition, writes a hash-chained audit trail and enforces the invariants that make
autonomy safe:

  * nothing executes without a policy decision (and, when required, a human approval
    from an identity other than the agent);
  * at most one change at a time, then verify before doing anything else;
  * recovery is decided by the verifier, never by the agent; a failed verification
    triggers rollback and escalation;
  * if the audit log is unavailable, the loop stops before acting (fail-closed).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from tourniquet.core.audit import AuditLog, AuditUnavailableError
from tourniquet.core.ledger import EvidenceLedger
from tourniquet.core.models import Alert, Autonomy, Decision, Incident, Stage, utcnow
from tourniquet.core.state import StateStore
from tourniquet.observability import span
from tourniquet.runbooks.library import RunbookLibrary
from tourniquet.runbooks.schema import VerifyCheck
from tourniquet.stages.base import (
    AuthorizerStage,
    ExecutorStage,
    InvestigatorStage,
    LearnerStage,
    ProposerStage,
    VerifierStage,
)
from tourniquet.stages.verify import checks_from_alert

Listener = Callable[[Incident, Stage, str], None]


@dataclass
class LoopOptions:
    dry_run: bool = False  # stop after authorization; never act
    max_autonomy: Autonomy = Autonomy.AUTO  # global cap (OBSERVE = investigate only)
    identity: str = "tourniquet-agent"


class Tourniquet:
    def __init__(
        self,
        investigator: InvestigatorStage,
        proposer: ProposerStage,
        authorizer: AuthorizerStage,
        executor: ExecutorStage,
        verifier: VerifierStage,
        learner: LearnerStage,
        runbooks: RunbookLibrary,
        audit: AuditLog,
        state: StateStore,
        options: LoopOptions | None = None,
        listeners: list[Listener] | None = None,
    ) -> None:
        self.investigator = investigator
        self.proposer = proposer
        self.authorizer = authorizer
        self.executor = executor
        self.verifier = verifier
        self.learner = learner
        self.runbooks = runbooks
        self.audit = audit
        self.state = state
        self.opts = options or LoopOptions()
        self.listeners = listeners or []

    # -- helpers -------------------------------------------------------------------
    def _enter(self, inc: Incident, stage: Stage, message: str, **data: object) -> None:
        inc.stage = stage
        inc.log(stage, message, **data)
        self.audit.record(self.opts.identity, f"stage.{stage.value}", inc.id, message=message, **data)
        self.state.save(inc)
        for fn in self.listeners:
            fn(inc, stage, message)

    def _verify_checks(self, inc: Incident, runbook_id: str | None) -> list[VerifyCheck]:
        rb = self.runbooks.get(runbook_id) if runbook_id else None
        if rb and rb.verify:
            return rb.rendered_verify({"service": inc.alert.service})
        return checks_from_alert(inc.alert)

    # -- the loop ------------------------------------------------------------------
    def handle(self, alert: Alert) -> Incident:
        inc = Incident(alert=alert)
        try:
            with span("tourniquet.incident", **{"tourniquet.service": alert.service,
                                                 "tourniquet.severity": alert.severity.value}):
                self._run(inc)
        except AuditUnavailableError as exc:
            # Fail closed: we can't prove what we did, so we stop doing things.
            inc.stage = Stage.FAILED
            inc.log(Stage.FAILED, f"audit log unavailable, stopping before any further action: {exc}")
            self.state.save(inc)
        inc.finished_at = utcnow()
        self.state.save(inc)
        return inc

    def _run(self, inc: Incident) -> None:
        a = inc.alert
        self._enter(inc, Stage.RECEIVED, f"{a.severity.value} alert on {a.service}: {a.title}")

        # 1. INVESTIGATE --------------------------------------------------------------
        ledger = EvidenceLedger()
        self._enter(inc, Stage.INVESTIGATING, f"investigator={getattr(self.investigator, 'name', '?')}")
        inv = self.investigator.run(inc, ledger)
        inc.usage.add(inv.usage)
        inc.evidence = ledger.all()
        if inv.diagnosis is not None:
            valid, invalid = ledger.validate_citations(inv.diagnosis.evidence_ids)
            inv.diagnosis.evidence_ids = valid
            inv.diagnosis.invalid_citations = invalid
            inv.diagnosis.grounded = bool(valid) and not invalid
        inc.diagnosis = inv.diagnosis
        if inc.diagnosis is None:
            self._escalate(inc, "no diagnosis: " + "; ".join(inv.notes or ["investigator returned nothing"]))
            return
        d = inc.diagnosis
        flagged = len(ledger.flagged())
        self._enter(inc, Stage.INVESTIGATING,
                    f"diagnosis: {d.root_cause} ({d.category}, {d.confidence:.0%}, cites {len(d.evidence_ids)}, "
                    f"invalid {len(d.invalid_citations)})", evidence=len(inc.evidence), injection_flags=flagged)

        if self.opts.max_autonomy <= Autonomy.OBSERVE:
            self._finish(inc, Stage.ESCALATED, "observe-only mode: diagnosis delivered, no proposals")
            return

        # 2. PROPOSE ------------------------------------------------------------------
        inc.proposals = self.proposer.run(inc, inv, ledger)
        viable = [p for p in inc.proposals if not p.rejected_reason]
        rejected = len(inc.proposals) - len(viable)
        self._enter(inc, Stage.PROPOSING, f"{len(viable)} viable proposal(s), {rejected} rejected",
                    proposals=[f"{p.action} {p.params}" for p in inc.proposals])
        if not viable:
            self._escalate(inc, "no viable action; handing the cited diagnosis to a human")
            return

        # 3. AUTHORIZE (first proposal that is allowed or approved wins) --------------
        chosen = None
        self._enter(inc, Stage.AUTHORIZING, "evaluating policy")
        for p in viable:
            decision, approval = self.authorizer.run(inc, p)
            inc.decisions.append(decision)
            if approval:
                inc.approvals.append(approval)
            ok = decision.decision == Decision.ALLOW or (
                decision.decision == Decision.REQUIRE_APPROVAL and approval is not None and approval.approved)
            who = f" (approved by {approval.approver})" if approval and approval.approved else ""
            self._enter(inc, Stage.AUTHORIZING, f"{p.action}: {decision.decision.value}{who}",
                        reasons=decision.reasons, approver=approval.approver if approval else None)
            if ok:
                chosen = p
                break
        if chosen is None:
            self._escalate(inc, "no proposal was authorized")
            return
        if self.opts.dry_run:
            self._finish(inc, Stage.ESCALATED, f"dry run: would execute {chosen.action} {chosen.params}")
            return

        # 4. ACT ----------------------------------------------------------------------
        self._enter(inc, Stage.ACTING, f"executing {chosen.action} {chosen.params}")
        result = self.executor.run(inc, chosen)
        inc.results.append(result)
        self._enter(inc, Stage.ACTING, f"{chosen.action} {'succeeded' if result.success else 'FAILED'}: "
                    f"{result.output[:120]}")
        if not result.success:
            self._escalate(inc, "action failed to execute")
            return

        # 5. VERIFY (independent of the agent) -----------------------------------------
        checks = self._verify_checks(inc, chosen.runbook_id)
        self._enter(inc, Stage.VERIFYING, f"running {len(checks)} independent check(s)")
        inc.verification = self.verifier.run(inc, checks)
        summary = ", ".join(f"{c.name}={'pass' if c.passed else 'FAIL'}({c.observed})" for c in inc.verification.checks)
        self._enter(inc, Stage.VERIFYING, f"verification {'PASSED' if inc.verification.passed else 'FAILED'}: {summary}")

        if not inc.verification.passed:
            rb = self.executor.rollback(inc, result)
            if rb is not None:
                inc.results.append(rb)
                inc.rolled_back = rb.success
            self._enter(inc, Stage.VERIFYING, f"rolled back: {rb.output[:100] if rb else 'not reversible'}")
            self._escalate(inc, "fix not verified; rolled back and escalated")
            return

        self._finish(inc, Stage.RESOLVED, "recovery verified by independent checks")

    def _escalate(self, inc: Incident, why: str) -> None:
        self._finish(inc, Stage.ESCALATED, why)

    def _finish(self, inc: Incident, final: Stage, why: str) -> None:
        # 6. LEARN (always) -----------------------------------------------------------
        inc.log(Stage.LEARNING, "writing postmortem draft, eval case, trust updates")
        inc.stage = final
        inc.finished_at = utcnow()
        inc.log(final, why)
        inc.learn = self.learner.run(inc)
        self.audit.record(self.opts.identity, f"stage.{final.value}", inc.id, message=why)
        self.state.save(inc)
        for fn in self.listeners:
            fn(inc, final, why)
