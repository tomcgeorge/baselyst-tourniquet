---
id: rb-dependency-degradation
title: Timeouts caused by a degraded upstream dependency
services: ["*"]
symptoms: [latency_high, timeouts, error_rate_high, upstream_errors]
severity: [sev1, sev2]
category: dependency
owner: platform-team
signals:
  - tool: query_logs
    args: {service: "{{service}}", pattern: "timeout|deadline|upstream", minutes: 30}
    expect: "(?i)timeout calling|deadline exceeded|upstream"
  - tool: get_service_topology
    args: {}
actions:
  - action: rollback_release
    params: {service: "<the degraded dependency>"}
    when: The dependency itself had a recent release or config change that explains its degradation
verify:
  - name: caller latency under SLO
    metric: latency_p99_ms
    service: "{{service}}"
    op: "<"
    threshold: 500
    wait_seconds: 120
  - name: caller error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 120
rollback: auto
---

# Timeouts caused by a degraded upstream dependency

**Use when** the alerting service logs timeouts or deadline errors calling another service.

1. Read the caller's logs: which dependency is timing out?
2. Use the topology to confirm the call path, then check the dependency's own latency, CPU and recent deploys.
3. Fix the **dependency**, not the caller. Restarting or scaling the caller usually makes a retry storm worse.
4. If the dependency changed recently (release or retry/timeout config), roll the dependency back.
5. Verify on the **caller**: its latency and error rate must recover.

The action's `service` placeholder is intentionally not templated: the investigator must name
the dependency from evidence. A static runbook follower cannot do this step.
