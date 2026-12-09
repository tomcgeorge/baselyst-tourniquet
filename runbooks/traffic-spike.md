---
id: rb-traffic-spike
title: Saturation from a traffic spike (scale out)
services: ["*"]
symptoms: [latency_high, cpu_high, saturation, queue_depth_high]
severity: [sev2, sev3]
category: capacity
owner: platform-team
signals:
  - tool: query_metrics
    args: {service: "{{service}}", metric: cpu_pct}
    expect: "cpu_pct=(8[5-9]|9[0-9])"
  - tool: query_logs
    args: {service: "{{service}}", pattern: "saturated|rps=", minutes: 15}
    expect: "(?i)saturated|rps="
actions:
  - action: scale_deployment
    params: {service: "{{service}}", factor: 2}
    when: CPU is saturated, request rate is well above baseline, and no recent change explains it
verify:
  - name: p99 latency under SLO
    metric: latency_p99_ms
    service: "{{service}}"
    op: "<"
    threshold: 500
    wait_seconds: 180
  - name: CPU below 80%
    metric: cpu_pct
    service: "{{service}}"
    op: "<"
    threshold: 80
    wait_seconds: 180
rollback: auto
---

# Saturation from a traffic spike

1. Confirm request rate is above baseline and CPU is saturated.
2. Check there was no recent release (a regression can also burn CPU).
3. Scale out by 2x (bounded by policy). Do not scale to more than the policy maximum.
4. Verify latency and CPU recover. If CPU stays high per pod after scaling, it's not load: escalate.
