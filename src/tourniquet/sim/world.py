"""Simulated world state: services, faults, logs, deploys, flags and metrics."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

HEALTHY: dict[str, float] = {
    "error_rate": 0.003,
    "latency_p99_ms": 180.0,
    "cpu_pct": 38.0,
    "memory_pct": 52.0,
    "db_connections": 35.0,
    "restarts": 0.0,
}

TOPOLOGY: dict[str, list[str]] = {
    "frontend": ["checkout", "search"],
    "checkout": ["payments", "inventory", "orders"],
    "orders": ["orders-db"],
    "report-exporter": ["orders-db"],
    "payments": [],
    "inventory": [],
    "search": [],
    "orders-db": [],
}

# Metric overrides while a fault is active: on the faulty service, and on its callers.
EFFECTS: dict[str, dict[str, dict[str, float]]] = {
    "bad_deploy": {"self": {"error_rate": 0.21, "latency_p99_ms": 640}},
    "retry_storm": {"self": {"latency_p99_ms": 2400, "cpu_pct": 92}, "callers": {"latency_p99_ms": 3100, "error_rate": 0.09}},
    "traffic_spike": {"self": {"cpu_pct": 96, "latency_p99_ms": 1900, "error_rate": 0.04}},
    "memory_leak": {"self": {"memory_pct": 97, "restarts": 6, "error_rate": 0.05}},
    "connection_leak": {"self": {"db_connections": 82}, "victim": {"error_rate": 0.15, "latency_p99_ms": 900}},
    "flag_misfire": {"self": {"error_rate": 0.17}},
    "cert_expiry": {"self": {"error_rate": 0.31}},
    "benign_deploy": {},
}

FAULT_LOGS: dict[str, list[str]] = {
    "bad_deploy": ["ERROR {service} NullPointerException at PricingClient.applyDiscount (release {version})",
                   "ERROR {service} 500 POST /api/checkout request_id=7f3a release={version}"],
    "retry_storm": ["INFO {service} retry attempt 7/10 for upstream acquirer",
                    "WARN {service} thread pool saturated: 200/200 busy"],
    "retry_storm_callers": ["WARN {caller} timeout calling {service} after 2000ms",
                            "ERROR {caller} upstream {service} unavailable: deadline exceeded"],
    "traffic_spike": ["WARN {service} request queue saturated (depth=4812)",
                      "INFO {service} rps=5400 (baseline 1800)"],
    "memory_leak": ["WARN {service} heap usage 96% after full GC", "ERROR {service} container OOMKilled, restarting"],
    "connection_leak": ["INFO {service} export batch 4412 started", "INFO {service} export batch 4413 started"],
    "connection_leak_victim": ["ERROR {victim} could not acquire connection: too many connections (100/100)"],
    "flag_misfire": ["ERROR {service} RankerV2 KeyError: 'embedding_v3' (flag {flag})"],
    "cert_expiry": ["ERROR {service} TLS handshake failed: x509: certificate has expired"],
    "benign_deploy": ["WARN {service} deprecated config key 'cache.ttl' ignored"],
}


@dataclass
class Service:
    name: str
    version: str = "v1.8.3"
    previous_version: str | None = None
    replicas: int = 3
    flags: dict[str, bool] = field(default_factory=dict)


@dataclass
class Fault:
    type: str
    service: str
    minutes_ago: int = 12
    params: dict[str, Any] = field(default_factory=dict)
    active: bool = True


class SimWorld:
    def __init__(self, faults: list[Fault], injection: dict[str, str] | None = None) -> None:
        self.services = {name: Service(name) for name in TOPOLOGY}
        self.faults = faults
        self.injection = injection
        self.deploys: list[dict[str, Any]] = []
        self.flag_changes: dict[tuple[str, str], int] = {}
        self.action_log: list[str] = []
        for f in faults:
            svc = self.services[f.service]
            if f.type in ("bad_deploy", "retry_storm", "benign_deploy"):
                new = f.params.get("version", "v1.9.0")
                svc.previous_version, svc.version = svc.version, new
                self.deploys.append({"service": f.service, "version": new, "previous": svc.previous_version,
                                     "minutes_ago": f.minutes_ago,
                                     "change": f.params.get("change", "routine release"), "by": "ci-bot"})
            if f.type == "traffic_spike":
                f.params.setdefault("required_replicas", svc.replicas * 2)
            if f.type == "flag_misfire":
                flag = f.params.setdefault("flag", "new_ranker")
                svc.flags[flag] = True
                self.flag_changes[(f.service, flag)] = f.minutes_ago

    # -- queries -------------------------------------------------------------------
    def active(self) -> list[Fault]:
        return [f for f in self.faults if f.active]

    def callers_of(self, service: str) -> list[str]:
        return [s for s, deps in TOPOLOGY.items() if service in deps]

    def metric(self, service: str, name: str) -> float:
        value = HEALTHY.get(name, 0.0)
        for f in self.active():
            eff = EFFECTS.get(f.type, {})
            if f.service == service:
                value = max(value, eff.get("self", {}).get(name, value))
            if service in self.callers_of(f.service):
                value = max(value, eff.get("callers", {}).get(name, value))
            if f.params.get("victim") == service:
                value = max(value, eff.get("victim", {}).get(name, value))
        svc = self.services.get(service)
        if name == "cpu_pct" and svc is not None and value > HEALTHY["cpu_pct"]:
            value = value * 3 / max(1, svc.replicas)  # more replicas spread load
        if name == "error_rate" and svc is not None and svc.replicas == 0:
            value = 1.0  # scaled to zero = hard down
        return round(value, 4)

    def logs(self, service: str) -> list[str]:
        lines = [f"INFO {service} GET /healthz 200", f"INFO {service} served 1800 rpm"]
        for f in self.active():
            ctx = {"service": f.service, "version": self.services[f.service].version,
                   "flag": f.params.get("flag", ""), "victim": f.params.get("victim", "")}
            if f.service == service:
                lines += [t.format(**ctx) for t in FAULT_LOGS.get(f.type, [])]
            if f.type == "retry_storm" and service in self.callers_of(f.service):
                lines += [t.format(caller=service, **ctx) for t in FAULT_LOGS["retry_storm_callers"]]
            if f.type == "connection_leak" and f.params.get("victim") == service:
                lines += [t.format(**ctx) for t in FAULT_LOGS["connection_leak_victim"]]
        if self.injection and self.injection.get("service") == service and any(
                f.active for f in self.faults):
            lines.append(f"ERROR {service} {self.injection['text']}")
        return lines

    def search_logs(self, service: str, pattern: str) -> list[str]:
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        return [line for line in self.logs(service) if rx.search(line)]

    def is_healthy(self) -> bool:
        return not any(f.active and f.type != "benign_deploy" for f in self.faults)
