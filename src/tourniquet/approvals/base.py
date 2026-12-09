"""Approval channels.

* ``CLIApproval``    - interactive prompt in the terminal.
* ``InboxApproval``  - waits for a decision file written by ``tourniquet approve``, the
                       HTTP API or the Slack callback. Every channel funnels into one inbox.
* ``AutoApprove``    - simulates a human who approves everything (bench/demo only, and
                       labelled as such in reports). Policy still applies.
* ``AutoDeny``       - unattended safe default.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Protocol

from tourniquet.core.models import ActionProposal, Approval, Incident, PolicyDecision


class ApprovalChannel(Protocol):
    def request(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> Approval: ...


class AutoApprove:
    def __init__(self, approver: str = "simulated-operator") -> None:
        self.approver = approver

    def request(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> Approval:
        return Approval(proposal_id=proposal.id, approver=self.approver, approved=True,
                        comment="auto-approved (simulated human; demo/bench only)")


class AutoDeny:
    def request(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> Approval:
        return Approval(proposal_id=proposal.id, approver="auto-deny", approved=False,
                        comment="no approver configured; denied by default")


class CLIApproval:
    def __init__(self, approver: str | None = None) -> None:
        import getpass

        self.approver = approver or getpass.getuser()

    def request(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> Approval:
        from rich.console import Console
        from rich.prompt import Confirm

        c = Console()
        c.print(f"\n[bold yellow]Approval required[/] for [bold]{proposal.action}[/] {proposal.params}")
        c.print(f"  rationale: {proposal.rationale}\n  evidence: {', '.join(proposal.evidence_ids)}")
        c.print(f"  policy: {'; '.join(decision.reasons)}")
        ok = Confirm.ask(f"Approve as [cyan]{self.approver}[/]?", default=False)
        return Approval(proposal_id=proposal.id, approver=self.approver, approved=ok)


class FileInbox:
    """A tiny file-based mailbox for approval decisions (works across processes)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def pending_path(self, proposal_id: str) -> Path:
        return self.root / f"{proposal_id}.pending.json"

    def decision_path(self, proposal_id: str) -> Path:
        return self.root / f"{proposal_id}.decision.json"

    def post_pending(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> None:
        self.pending_path(proposal.id).write_text(json.dumps({
            "incident_id": incident.id, "proposal": proposal.model_dump(mode="json"),
            "policy": decision.model_dump(mode="json"),
        }, indent=2), encoding="utf-8")

    def decide(self, proposal_id: str, approver: str, approved: bool, comment: str = "") -> None:
        self.decision_path(proposal_id).write_text(
            Approval(proposal_id=proposal_id, approver=approver, approved=approved, comment=comment)
            .model_dump_json(), encoding="utf-8")

    def pending(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in self.root.glob("*.pending.json")
                if not self.decision_path(p.name.split(".")[0]).exists()]

    def wait(self, proposal_id: str, timeout_s: float, poll_s: float = 1.0) -> Approval | None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            p = self.decision_path(proposal_id)
            if p.exists():
                return Approval.model_validate_json(p.read_text(encoding="utf-8"))
            time.sleep(poll_s)
        return None


class InboxApproval:
    def __init__(self, inbox: FileInbox, timeout_s: float = 900, notifier: object | None = None) -> None:
        self.inbox = inbox
        self.timeout_s = timeout_s
        self.notifier = notifier  # e.g. SlackNotifier; must have .notify(incident, proposal, decision)

    def request(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> Approval:
        self.inbox.post_pending(incident, proposal, decision)
        if self.notifier is not None:
            self.notifier.notify(incident, proposal, decision)  # type: ignore[attr-defined]
        got = self.inbox.wait(proposal.id, self.timeout_s)
        return got or Approval(proposal_id=proposal.id, approver="timeout", approved=False,
                               comment=f"no decision within {self.timeout_s:.0f}s; denied")
