---
id: rb-feature-flag
title: Errors after a feature flag change
services: ["*"]
symptoms: [error_rate_high, 5xx_spike]
severity: [sev1, sev2, sev3]
category: config
owner: platform-team
signals:
  - tool: get_feature_flags
    args: {service: "{{service}}"}
    expect: "changed ([0-9]|[1-5][0-9]) minutes ago"
actions:
  - action: toggle_feature_flag
    params: {service: "{{service}}", flag: "<flag that changed>", enabled: false}
    when: A flag was switched on shortly before the errors and logs reference the flagged code path
verify:
  - name: error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 60
rollback: auto
---

# Errors after a feature flag change

1. List flags that changed in the last hour.
2. Match the flag to errors in logs (new code path, new exception).
3. Turn the flag off. Flags exist precisely so this is cheap and reversible.
4. Verify error rate recovers.
