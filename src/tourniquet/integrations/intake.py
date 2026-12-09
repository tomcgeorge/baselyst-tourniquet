"""Alert intake: normalise Alertmanager and PagerDuty webhooks into ``Alert``. ✅ (pure parsing)"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from tourniquet.core.models import Alert, Severity

_SEV = {"critical": Severity.SEV1, "high": Severity.SEV2, "error": Severity.SEV2, "warning": Severity.SEV3,
        "low": Severity.SEV3, "info": Severity.SEV4, "P1": Severity.SEV1, "P2": Severity.SEV2,
        "P3": Severity.SEV3, "P4": Severity.SEV4, "P5": Severity.SEV4}


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def from_alertmanager(payload: dict[str, Any], environment: str = "production") -> list[Alert]:
    """Prometheus Alertmanager webhook (version 4). Only firing alerts are returned."""
    out = []
    for a in payload.get("alerts", []):
        if a.get("status", "firing") != "firing":
            continue
        labels: dict[str, str] = a.get("labels", {})
        ann: dict[str, str] = a.get("annotations", {})
        kwargs: dict[str, Any] = {}
        if started := _ts(a.get("startsAt")):
            kwargs["started_at"] = started
        out.append(Alert(
            source="alertmanager",
            title=ann.get("summary") or labels.get("alertname", "alert"),
            service=labels.get("service") or labels.get("app") or labels.get("job", "unknown"),
            severity=_SEV.get(labels.get("severity", "warning"), Severity.SEV3),
            environment=labels.get("env", environment),
            symptoms=[s.strip() for s in labels.get("symptoms", "").split(",") if s.strip()],
            labels=labels, description=ann.get("description", ""), raw=a, **kwargs,
        ))
    return out


def from_pagerduty(payload: dict[str, Any], environment: str = "production") -> Alert | None:
    """PagerDuty V3 webhook (incident.triggered)."""
    ev = payload.get("event", {})
    if ev.get("event_type") not in (None, "incident.triggered"):
        return None
    d = ev.get("data", {})
    prio = (d.get("priority") or {}).get("summary") if isinstance(d.get("priority"), dict) else None
    sev = _SEV.get(prio or "", Severity.SEV1 if d.get("urgency") == "high" else Severity.SEV3)
    kwargs: dict[str, Any] = {}
    if started := _ts(d.get("created_at")):
        kwargs["started_at"] = started
    return Alert(
        source="pagerduty",
        title=d.get("title", "PagerDuty incident"),
        service=(d.get("service") or {}).get("summary", "unknown"),
        severity=sev, environment=environment,
        labels={"pagerduty_id": d.get("id", ""), "html_url": d.get("html_url", "")},
        raw=payload, **kwargs,
    )
