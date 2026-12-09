"""Stage contracts. Implement any of these to customise one step without touching the rest.

    investigate → propose → authorize → act → verify → learn
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from tourniquet.core.ledger import EvidenceLedger
from tourniquet.core.models import (
    ActionProposal,
    ActionResult,
    Approval,
    Diagnosis,
    Incident,
    LearnArtifacts,
    PolicyDecision,
    Usage,
    Verification,
)
from tourniquet.runbooks.schema import VerifyCheck


@dataclass
class Investigation:
    diagnosis: Diagnosis | None
    proposals: list[ActionProposal] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    notes: list[str] = field(default_factory=list)


class InvestigatorStage(Protocol):
    """Read-only. Gathers evidence into the ledger and returns a cited diagnosis."""

    name: str

    def run(self, incident: Incident, ledger: EvidenceLedger) -> Investigation: ...


class ProposerStage(Protocol):
    """Grounds raw proposals in the action catalog, runbooks and the ledger."""

    def run(self, incident: Incident, investigation: Investigation, ledger: EvidenceLedger) -> list[ActionProposal]: ...


class AuthorizerStage(Protocol):
    """Policy + approvals. Decides; never executes."""

    def run(self, incident: Incident, proposal: ActionProposal) -> tuple[PolicyDecision, Approval | None]: ...


class ExecutorStage(Protocol):
    def run(self, incident: Incident, proposal: ActionProposal) -> ActionResult: ...
    def rollback(self, incident: Incident, result: ActionResult) -> ActionResult | None: ...


class VerifierStage(Protocol):
    """Independent of the agent: measures the system, not the agent's claims."""

    def run(self, incident: Incident, checks: list[VerifyCheck]) -> Verification: ...


class LearnerStage(Protocol):
    def run(self, incident: Incident) -> LearnArtifacts: ...
