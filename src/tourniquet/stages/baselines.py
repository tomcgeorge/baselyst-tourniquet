"""Non-LLM responders used as bench baselines.

* ``NoOpInvestigator``: does nothing. Any "recovery" it gets is the system healing itself,
  which keeps everyone honest about what the agent adds.
* ``RunbookBaselineInvestigator``: a deterministic runbook follower. Retrieves runbooks by
  symptom, runs their signal checks against the alerting service, and proposes the
  best-matching runbook's action. It never looks upstream, so it fails on dependency
  faults by design. That gap is what an LLM investigator has to beat.
"""

from __future__ import annotations

import re

from tourniquet.core.ledger import EvidenceLedger
from tourniquet.core.models import ActionProposal, Diagnosis, Incident
from tourniquet.runbooks.library import RunbookLibrary
from tourniquet.runbooks.schema import render
from tourniquet.stages.base import Investigation
from tourniquet.tools.base import ToolContext, ToolRegistry


class NoOpInvestigator:
    name = "noop"

    def run(self, incident: Incident, ledger: EvidenceLedger) -> Investigation:
        return Investigation(None, notes=["no-op control: did nothing"])


class RunbookBaselineInvestigator:
    name = "runbook-baseline"

    def __init__(self, library: RunbookLibrary, tools: ToolRegistry, k: int = 3) -> None:
        self.library = library
        self.tools = tools
        self.k = k

    def run(self, incident: Incident, ledger: EvidenceLedger) -> Investigation:
        alert = incident.alert
        variables = {"service": alert.service}
        ctx = ToolContext(alert=alert, environment=alert.environment)
        best = None  # (score, runbook, evidence_ids)
        for rb, search_score in self.library.search(" ".join(alert.symptoms), alert, k=self.k):
            matched, ids = 0, []
            for sig in rb.signals:
                ev = self.tools.call(sig.tool, render(sig.args, variables), ctx, ledger)
                ids.append(ev.id)
                text = f"{ev.summary}\n{ev.data}"
                if sig.expect and re.search(sig.expect, text):
                    matched += 1
            score = matched * 10 + search_score
            if (matched or not rb.signals) and (best is None or score > best[0]):
                best = (score, rb, ids)

        if best is None:
            return Investigation(None, notes=["no runbook's signals matched"])
        _, rb, ids = best
        diag = Diagnosis(
            summary=f"Signals match runbook {rb.id}: {rb.title}",
            root_cause=rb.title,
            root_cause_components=[alert.service],
            category=rb.category,
            confidence=0.5,
            evidence_ids=ids,
        )
        proposals = [
            ActionProposal(action=a.action, params=render(a.params, variables), runbook_id=rb.id,
                           rationale=a.when or f"listed in {rb.id}", evidence_ids=ids)
            for a in rb.actions
        ]
        return Investigation(diag, proposals)
