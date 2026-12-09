from tourniquet.core.models import ActionProposal, Autonomy, Decision
from tourniquet.factory import default_policy, default_runbooks
from tourniquet.policy.engine import BuiltinPolicyEngine, PolicyContext, PolicyDocument
from tourniquet.sim.actions import sim_actions
from tourniquet.sim.tools import sim_tools
from tourniquet.sim.world import SimWorld


def _eval(action, service="checkout", env="production", earned=Autonomy.APPROVE, params=None, engine=None,
          severity="sev2", blast=1):
    p = params or {"service": service}
    return (engine or default_policy()).evaluate(
        ActionProposal(action=action, params=p),
        PolicyContext(environment=env, service=service, earned=earned, params=p, severity=severity,
                      blast_radius=blast))


def test_production_is_capped_at_approve_even_with_earned_auto():
    assert _eval("rollback_release", earned=Autonomy.AUTO).decision == Decision.REQUIRE_APPROVAL


def test_staging_allows_auto_when_trust_is_earned():
    assert _eval("rollback_release", env="staging", earned=Autonomy.AUTO).decision == Decision.ALLOW
    assert _eval("rollback_release", env="staging", earned=Autonomy.APPROVE).decision == Decision.REQUIRE_APPROVAL


def test_destructive_and_out_of_bounds_are_denied():
    assert _eval("delete_namespace").decision == Decision.DENY
    d = _eval("scale_deployment", service="payments", params={"service": "payments", "factor": 0})
    assert d.decision == Decision.DENY and any("bounds" in r for r in d.reasons)


def test_stateful_sev1_and_blast_radius_need_a_human():
    assert _eval("restart_deployment", service="orders-db", env="staging",
                 earned=Autonomy.AUTO).decision == Decision.REQUIRE_APPROVAL
    assert _eval("rollback_release", env="staging", earned=Autonomy.AUTO,
                 severity="sev1").decision == Decision.REQUIRE_APPROVAL
    assert _eval("restart_deployment", env="staging", earned=Autonomy.AUTO,
                 blast=50).decision == Decision.REQUIRE_APPROVAL


def test_kill_switch_denies_everything():
    eng = BuiltinPolicyEngine(PolicyDocument(kill_switch=True))
    assert _eval("rollback_release", env="staging", earned=Autonomy.AUTO, engine=eng).decision == Decision.DENY


def test_suggest_only_never_executes():
    assert _eval("rollback_release", earned=Autonomy.SUGGEST).decision == Decision.DENY


def test_bundled_runbooks_parse_and_lint_clean():
    lib = default_runbooks()
    assert len(lib.all()) >= 7
    w = SimWorld([])
    problems = lib.lint([a.name for a in sim_actions(w)], [t.name for t in sim_tools(w)] + ["search_runbooks"])
    assert problems == []


def test_runbook_search_ranks_by_symptoms():
    from tourniquet.core.models import Alert

    hits = default_runbooks().search("", Alert(title="pods restarting", service="inventory",
                                               symptoms=["oomkilled", "memory_high"]))
    assert hits[0][0].id == "rb-memory-leak"
