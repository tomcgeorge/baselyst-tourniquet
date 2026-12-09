"""Data models shared by every stage of the loop.

Everything that crosses a stage boundary is a pydantic model, so incidents can be
persisted, replayed, diffed and turned into eval cases without custom serialisers.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, Field


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class Severity(StrEnum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEV4 = "sev4"


class Stage(StrEnum):
    RECEIVED = "received"
    INVESTIGATING = "investigating"
    PROPOSING = "proposing"
    AUTHORIZING = "authorizing"
    ACTING = "acting"
    VERIFYING = "verifying"
    LEARNING = "learning"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"


class Autonomy(IntEnum):
    """How much the agent may do on its own. Capped globally, earned per action."""

    OBSERVE = 0  # investigate only, never propose
    SUGGEST = 1  # propose, a human executes
    APPROVE = 2  # execute after a human approves
    AUTO = 3  # execute within policy bounds, verify, auto-rollback


class Alert(BaseModel):
    id: str = Field(default_factory=lambda: new_id("alert"))
    source: str = "manual"
    title: str
    service: str
    severity: Severity = Severity.SEV2
    environment: str = "production"
    symptoms: list[str] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    description: str = ""
    started_at: datetime = Field(default_factory=utcnow)
    raw: dict[str, Any] = Field(default_factory=dict)


class Evidence(BaseModel):
    """One observation, recorded the moment a tool returns. Diagnoses must cite these IDs."""

    id: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    summary: str
    data: Any = None
    sha256: str
    collected_at: datetime = Field(default_factory=utcnow)
    untrusted: bool = True
    injection_flags: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    statement: str
    status: str = "open"  # open | supported | refuted
    confidence: float = 0.0
    evidence_ids: list[str] = Field(default_factory=list)


class Diagnosis(BaseModel):
    summary: str
    root_cause: str
    root_cause_components: list[str] = Field(default_factory=list)
    category: str = "unknown"
    confidence: float = 0.0
    evidence_ids: list[str] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    # Filled in by the framework, never by the model:
    invalid_citations: list[str] = Field(default_factory=list)
    grounded: bool = False


class ActionProposal(BaseModel):
    id: str = Field(default_factory=lambda: new_id("act"))
    action: str
    params: dict[str, Any] = Field(default_factory=dict)
    runbook_id: str | None = None
    rationale: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    expected_effect: str = ""
    rejected_reason: str | None = None  # set by the proposer if it fails grounding


class Decision(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class PolicyDecision(BaseModel):
    proposal_id: str
    decision: Decision
    reasons: list[str] = Field(default_factory=list)
    autonomy: Autonomy = Autonomy.SUGGEST
    blast_radius: int = 1


class Approval(BaseModel):
    proposal_id: str
    approver: str
    approved: bool
    comment: str = ""
    at: datetime = Field(default_factory=utcnow)


class ActionResult(BaseModel):
    proposal_id: str
    action: str
    success: bool
    output: str = ""
    rollback_token: dict[str, Any] | None = None
    executed_at: datetime = Field(default_factory=utcnow)
    is_rollback: bool = False


class CheckResult(BaseModel):
    name: str
    passed: bool
    observed: float | str | None = None
    expected: str = ""


class Verification(BaseModel):
    passed: bool
    checks: list[CheckResult] = Field(default_factory=list)
    at: datetime = Field(default_factory=utcnow)


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0
    tool_calls: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd
        self.llm_calls += other.llm_calls
        self.tool_calls += other.tool_calls


class TimelineEvent(BaseModel):
    at: datetime = Field(default_factory=utcnow)
    stage: Stage
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class LearnArtifacts(BaseModel):
    postmortem_path: str | None = None
    runbook_suggestion_path: str | None = None
    eval_case_path: str | None = None
    trust_updates: dict[str, int] = Field(default_factory=dict)


class Incident(BaseModel):
    id: str = Field(default_factory=lambda: new_id("inc"))
    alert: Alert
    stage: Stage = Stage.RECEIVED
    evidence: list[Evidence] = Field(default_factory=list)
    diagnosis: Diagnosis | None = None
    proposals: list[ActionProposal] = Field(default_factory=list)
    decisions: list[PolicyDecision] = Field(default_factory=list)
    approvals: list[Approval] = Field(default_factory=list)
    results: list[ActionResult] = Field(default_factory=list)
    verification: Verification | None = None
    rolled_back: bool = False
    learn: LearnArtifacts | None = None
    usage: Usage = Field(default_factory=Usage)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None

    def log(self, stage: Stage, message: str, **data: Any) -> None:
        self.timeline.append(TimelineEvent(stage=stage, message=message, data=data))

    @property
    def duration_seconds(self) -> float:
        end = self.finished_at or utcnow()
        return (end - self.started_at).total_seconds()

    @property
    def executed_results(self) -> list[ActionResult]:
        return [r for r in self.results if not r.is_rollback]
