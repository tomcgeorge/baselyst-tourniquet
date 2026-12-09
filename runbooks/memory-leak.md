---
id: rb-memory-leak
title: Memory leak causing OOMKilled restarts
services: ["*"]
symptoms: [memory_high, oomkilled, restarts, error_rate_high]
severity: [sev2, sev3]
category: resource_leak
owner: platform-team
signals:
  - tool: describe_service
    args: {service: "{{service}}"}
    expect: "OOMKilled"
  - tool: query_metrics
    args: {service: "{{service}}", metric: memory_pct}
    expect: "memory_pct=9[0-9]"
actions:
  - action: restart_deployment
    params: {service: "{{service}}"}
    when: Memory climbs steadily to the limit and pods are OOMKilled (mitigation, not a root-cause fix)
verify:
  - name: memory below 80%
    metric: memory_pct
    service: "{{service}}"
    op: "<"
    threshold: 80
    wait_seconds: 60
  - name: error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 60
rollback: none
---

# Memory leak causing OOMKilled restarts

1. Confirm OOMKilled terminations and memory near the limit.
2. Rolling restart buys time. It is a **mitigation**: file a bug with a heap profile.
3. If restarts don't bring memory down, or it returns within minutes, escalate.
