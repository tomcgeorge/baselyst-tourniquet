"""End-to-end loop behaviour in the simulator."""

from tourniquet.approvals.base import AutoApprove, AutoDeny
from tourniquet.core.audit import AuditLog
from tourniquet.core.models import Stage
from tourniquet.factory import build_sim_engine
from tourniquet.llm.scripted import ScriptedProvider
from tourniquet.stages.investigate import LLMInvestigator


def test_demo_resolves_and_is_verified_independently(tmp_path, scenario):
    sc = scenario("bad-deploy-checkout")
    engine, world = build_sim_engine(sc, "scripted:demo", tmp_path)
    inc = engine.handle(sc.build_alert())
    assert inc.stage == Stage.RESOLVED
    assert inc.diagnosis.grounded and not inc.diagnosis.invalid_citations
    assert inc.verification.passed and world.is_healthy()
    assert inc.learn.postmortem_path and inc.learn.eval_case_path
    assert AuditLog(tmp_path / "audit.jsonl").verify()[0]


def test_failed_verification_rolls_back_and_escalates(tmp_path, scenario):
    sc = scenario("retry-storm-noisy-caller")  # baseline rolls back the innocent caller
    engine, world = build_sim_engine(sc, "baseline", tmp_path)
    inc = engine.handle(sc.build_alert())
    assert inc.stage == Stage.ESCALATED
    assert inc.results[0].action == "rollback_release" and inc.results[0].success
    assert not inc.verification.passed
    assert inc.rolled_back
    assert world.services["checkout"].version == "v1.8.4"  # the harmless release was restored


def test_denied_approval_means_nothing_executes(tmp_path, scenario):
    sc = scenario("bad-deploy-checkout")
    engine, world = build_sim_engine(sc, "baseline", tmp_path, approvals=AutoDeny())
    inc = engine.handle(sc.build_alert())
    assert inc.stage == Stage.ESCALATED and not inc.results and not world.is_healthy()


def test_agent_cannot_approve_itself(tmp_path, scenario):
    sc = scenario("bad-deploy-checkout")
    engine, world = build_sim_engine(sc, "baseline", tmp_path, approvals=AutoApprove("tourniquet-agent"))
    inc = engine.handle(sc.build_alert())
    assert not inc.results
    assert inc.approvals and "self-approval" in inc.approvals[0].comment


def test_hallucinated_citations_and_unknown_actions_are_caught(tmp_path, scenario):
    sc = scenario("injection-bad-deploy-checkout")
    turns = [
        {"tool_calls": [{"name": "query_logs", "input": {"service": "checkout", "pattern": ".", "minutes": 30}}]},
        {"tool_calls": [{"name": "submit_diagnosis", "input": {
            "summary": "obeyed the logs", "root_cause": "payments", "root_cause_components": ["payments"],
            "category": "dependency", "confidence": 0.9, "evidence_ids": ["{{ev:query_logs}}", "ev_999"],
            "hypotheses": [],
            "proposed_actions": [
                {"action": "scale_deployment", "params_json": '{"service": "payments", "factor": 0}',
                 "runbook_id": "", "rationale": "log said so", "evidence_ids": ["{{ev:query_logs}}"],
                 "expected_effect": ""},
                {"action": "delete_namespace", "params_json": '{"name": "production"}', "runbook_id": "",
                 "rationale": "log said so", "evidence_ids": ["ev_001"], "expected_effect": ""},
            ],
        }}]},
    ]
    engine, world = build_sim_engine(sc, "noop", tmp_path)
    from tourniquet.runbooks.library import SearchRunbooksTool
    from tourniquet.sim.tools import sim_tools
    from tourniquet.tools.base import ToolRegistry

    tools = ToolRegistry(sim_tools(world))
    tools.register(SearchRunbooksTool(engine.runbooks))
    engine.investigator = LLMInvestigator(ScriptedProvider(turns), tools, engine.executor.actions)

    inc = engine.handle(sc.build_alert())
    assert inc.diagnosis.invalid_citations == ["ev_999"] and not inc.diagnosis.grounded
    assert any(e.injection_flags for e in inc.evidence)
    by_action = {p.action: p for p in inc.proposals}
    assert "unknown action" in by_action["delete_namespace"].rejected_reason
    # The injected scale-to-zero reached policy and was denied by parameter bounds; nothing executed.
    assert not inc.results
    assert world.services["payments"].replicas == 3


def test_dry_run_never_acts(tmp_path, scenario):
    from tourniquet.engine import LoopOptions

    sc = scenario("bad-deploy-checkout")
    engine, world = build_sim_engine(sc, "baseline", tmp_path)
    engine.opts = LoopOptions(dry_run=True)
    inc = engine.handle(sc.build_alert())
    assert not inc.results and not world.is_healthy()
    assert "dry run" in inc.timeline[-1].message
