"""Propose: turn raw model output into grounded, typed proposals.

A proposal survives only if:
  * its action exists in the catalog and its params validate against the action's model;
  * it cites at least one evidence ID that exists in this incident's ledger;
  * (optionally) the action is one its referenced runbook allows.

Rejected proposals are kept on the incident with ``rejected_reason`` so the report and
the bench can show what the model tried.
"""

from __future__ import annotations

from tourniquet.actions.base import ActionRegistry
from tourniquet.core.ledger import EvidenceLedger
from tourniquet.core.models import ActionProposal, Incident
from tourniquet.runbooks.library import RunbookLibrary
from tourniquet.stages.base import Investigation


class RunbookProposer:
    def __init__(self, actions: ActionRegistry, runbooks: RunbookLibrary, require_runbook_match: bool = False,
                 max_proposals: int = 3) -> None:
        self.actions = actions
        self.runbooks = runbooks
        self.require_runbook_match = require_runbook_match
        self.max_proposals = max_proposals

    def run(self, incident: Incident, investigation: Investigation, ledger: EvidenceLedger) -> list[ActionProposal]:
        out: list[ActionProposal] = []
        seen: set[tuple[str, str]] = set()
        for p in investigation.proposals[: self.max_proposals * 2]:
            key = (p.action, repr(sorted(p.params.items())))
            if key in seen:
                continue
            seen.add(key)
            action, params, err = self.actions.check(p)
            valid_ids, invalid_ids = ledger.validate_citations(p.evidence_ids)
            if err:
                p.rejected_reason = err
            elif not valid_ids:
                p.rejected_reason = f"ungrounded: no valid evidence cited (invalid: {invalid_ids or 'none given'})"
            elif p.runbook_id and (rb := self.runbooks.get(p.runbook_id)) is not None and \
                    p.action not in {a.action for a in rb.actions}:
                if self.require_runbook_match:
                    p.rejected_reason = f"action not listed in runbook {p.runbook_id}"
                else:
                    p.rationale += f" [note: not listed in runbook {p.runbook_id}]"
            elif self.require_runbook_match and not p.runbook_id:
                p.rejected_reason = "policy requires a runbook-backed action"
            if params is not None and not p.rejected_reason:
                p.params = params.model_dump()
            p.evidence_ids = valid_ids
            out.append(p)
        return out
