---
id: rb-bad-deploy
title: Error or latency spike right after a deployment
services: ["*"]
symptoms: [error_rate_high, 5xx_spike, latency_high]
severity: [sev1, sev2, sev3]
category: bad_deploy
owner: platform-team
signals:
  - tool: get_recent_deploys
    args: {service: "{{service}}"}
    expect: "deployed ([0-9]|[1-5][0-9]) minutes ago"
  - tool: query_logs
    args: {service: "{{service}}", pattern: "error|exception", minutes: 30}
    expect: "(?i)exception|error"
actions:
  - action: rollback_release
    params: {service: "{{service}}"}
    when: A release landed within ~60 minutes before the symptoms and errors point at new code
verify:
  - name: error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 120
  - name: p99 latency under SLO
    metric: latency_p99_ms
    service: "{{service}}"
    op: "<"
    threshold: 500
    wait_seconds: 120
rollback: auto
---

# Error or latency spike right after a deployment

**Use when** errors or latency jump shortly after a release of the alerting service.

1. Confirm the timing: did the symptom start within minutes of the release?
2. Check logs for new exception types or stack frames in recently changed code.
3. Rule out upstream dependencies: if a dependency is also degraded, use `dependency-degradation` instead.
4. Roll back to the previous release. Roll back first, debug later.
5. Verify error rate and latency return under SLO. If not, the release was not the cause: escalate.
6. Open a ticket for the owning team with the failing release and stack trace.
