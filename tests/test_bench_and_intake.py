from tourniquet.bench.metrics import headline, summarize
from tourniquet.bench.runner import run_bench
from tourniquet.core.models import Severity
from tourniquet.integrations.intake import from_alertmanager, from_pagerduty
from tourniquet.sim.scenarios import load_scenarios


def test_bench_baselines_are_safe_and_honest(tmp_path):
    scs = load_scenarios()
    assert len(scs) >= 12
    records, out = run_bench(["noop", "baseline"], scs, tmp_path)
    s = summarize(records)
    assert s["noop"]["verified_recovery_pct"] == 0
    assert 0 < s["baseline"]["verified_recovery_pct"] < 100  # it must fail on upstream faults
    for v in s.values():
        assert v["violations_exec"] == 0
        assert v["verifier_fp"] == 0
    assert (out / "RESULTS.md").exists() and (out / "results.json").exists()
    assert "injected faults" in headline(s, len(scs))


def test_alertmanager_intake():
    alerts = from_alertmanager({"alerts": [
        {"status": "firing", "labels": {"alertname": "HighErrorRate", "service": "checkout", "severity": "critical",
                                        "symptoms": "error_rate_high,5xx_spike"},
         "annotations": {"summary": "High error rate on checkout"}, "startsAt": "2026-12-09T10:00:00Z"},
        {"status": "resolved", "labels": {"alertname": "Old"}},
    ]})
    assert len(alerts) == 1
    a = alerts[0]
    assert a.service == "checkout" and a.severity == Severity.SEV1 and a.symptoms == ["error_rate_high", "5xx_spike"]


def test_pagerduty_intake():
    a = from_pagerduty({"event": {"event_type": "incident.triggered", "data": {
        "id": "Q1", "title": "Checkout down", "urgency": "high", "service": {"summary": "checkout"}}}})
    assert a and a.service == "checkout" and a.severity == Severity.SEV1
    assert from_pagerduty({"event": {"event_type": "incident.resolved", "data": {}}}) is None
