"""Example: plug your own evidence tool, action and probe into the Tourniquet loop.

Run:  uv run python examples/custom_tool_and_action.py
Everything here is in-memory, so you can read the flow without any infrastructure.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from tourniquet.actions.base import Action, ActionContext, ActionRegistry
from tourniquet.approvals.base import AutoApprove
from tourniquet.core.models import ActionProposal, ActionResult, Alert, Severity
from tourniquet.factory import assemble, default_policy, default_runbooks
from tourniquet.llm.scripted import ScriptedProvider
from tourniquet.runbooks.schema import VerifyCheck
from tourniquet.stages.investigate import LLMInvestigator
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, ToolRegistry, schema

# A toy "platform": one service with a bad feature flag.
STATE: dict[str, Any] = {"flags": {"new_pricing": True}, "error_rate": 0.31}


class ReadFlags(Tool):
    name = "read_flags"
    description = "List feature flags and their state for the platform."
    input_schema = schema({})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        return ToolOutput(summary=f"flags: {STATE['flags']} (new_pricing flipped 4 minutes ago)", data=STATE["flags"])


class FlagParams(BaseModel, extra="forbid"):
    service: str
    flag: str
    enabled: bool


class SetFlag(Action):
    name = "toggle_feature_flag"   # reuse a catalog name so the default policy covers it
    description = "Set a feature flag."
    params_model = FlagParams
    reversible = True

    def execute(self, proposal: ActionProposal, params: BaseModel, ctx: ActionContext) -> ActionResult:
        assert isinstance(params, FlagParams)
        before = STATE["flags"][params.flag]
        STATE["flags"][params.flag] = params.enabled
        STATE["error_rate"] = 0.004 if not STATE["flags"]["new_pricing"] else 0.31
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"{params.flag}: {before} -> {params.enabled}",
                            rollback_token={"flag": params.flag, "enabled": before})


class ToyProbe:
    """Independent verification: reads the platform's state, not the agent's claim."""

    def measure(self, check: VerifyCheck, alert: Alert) -> float | None:
        return STATE["error_rate"] if check.metric == "error_rate" else None


# A recorded investigation, so this runs offline. Swap in make_investigator("claude:claude-opus-5-5", ...).
TURNS = [
    {"tool_calls": [{"name": "read_flags", "input": {}}]},
    {"tool_calls": [{"name": "submit_diagnosis", "input": {
        "summary": "new_pricing flag flip caused errors", "root_cause": "new_pricing flag enabled",
        "root_cause_components": ["checkout"], "category": "config", "confidence": 0.8,
        "evidence_ids": ["{{ev:read_flags}}"], "hypotheses": [],
        "proposed_actions": [{"action": "toggle_feature_flag",
                              "params_json": '{"service": "checkout", "flag": "new_pricing", "enabled": false}',
                              "runbook_id": "", "rationale": "revert the flag", "evidence_ids": ["{{ev:read_flags}}"],
                              "expected_effect": "error rate back under SLO"}],
    }}]},
]

if __name__ == "__main__":
    import tempfile

    tools = ToolRegistry([ReadFlags()])
    actions = ActionRegistry([SetFlag()])
    engine = assemble(
        tools=tools, actions=actions, runbooks=default_runbooks(),
        investigator=LLMInvestigator(ScriptedProvider(TURNS), tools, actions),
        probe=ToyProbe(), policy=default_policy(),
        approvals=AutoApprove("example-human"), state_dir=tempfile.mkdtemp(),
        verifier_sleep=False,
    )
    alert = Alert(title="Checkout errors", service="checkout", severity=Severity.SEV2,
                  symptoms=["error_rate_high"], labels={"metric": "error_rate", "threshold": "0.02", "op": "<"})
    inc = engine.handle(alert)
    print(inc.stage.value, "|", inc.diagnosis.root_cause if inc.diagnosis else "-",
          "| verified:", inc.verification.passed if inc.verification else None)
