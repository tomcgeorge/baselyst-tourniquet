"""Verify: measure the system, not the agent's claims.

The verifier is deliberately dumb and independent: it evaluates the runbook's checks
(e.g. ``error_rate < 0.02`` for the alerting service) through a *probe* that should run
with its own read-only credentials. If there are no checks, recovery is **not** verified:
an unproven fix counts as a failed fix.
"""

from __future__ import annotations

import time
from typing import Protocol

from tourniquet.core.models import Alert, CheckResult, Incident, Verification
from tourniquet.runbooks.schema import VerifyCheck


class Probe(Protocol):
    def measure(self, check: VerifyCheck, alert: Alert) -> float | None: ...


def checks_from_alert(alert: Alert) -> list[VerifyCheck]:
    """Fallback when no runbook applies: invert the alert condition from its labels."""
    metric, threshold = alert.labels.get("metric"), alert.labels.get("threshold")
    if not metric or threshold is None:
        return []
    return [VerifyCheck(name=f"{metric} back within threshold", metric=metric, service=alert.service,
                        op=alert.labels.get("op", "<"), threshold=float(threshold))]  # type: ignore[arg-type]


class Verifier:
    def __init__(self, probe: Probe, sleep: bool = True) -> None:
        self.probe = probe
        self.sleep = sleep

    def run(self, incident: Incident, checks: list[VerifyCheck]) -> Verification:
        if not checks:
            return Verification(passed=False, checks=[CheckResult(
                name="no verification checks defined", passed=False, expected="at least one check")])
        results = []
        for check in checks:
            observed: float | None = None
            passed = False
            attempts = max(1, check.retries)
            for i in range(attempts):
                if self.sleep and check.wait_seconds and i:
                    time.sleep(check.wait_seconds / attempts)
                observed = self.probe.measure(check, incident.alert)
                if observed is not None and check.evaluate(observed):
                    passed = True
                    break
            results.append(CheckResult(name=check.name, passed=passed, observed=observed,
                                       expected=f"{check.metric or check.promql} {check.op} {check.threshold}"))
        return Verification(passed=all(r.passed for r in results), checks=results)
