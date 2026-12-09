---
id: rb-certificate-expiry
title: TLS certificate expired
services: ["*"]
symptoms: [tls_errors, error_rate_high, handshake_failures]
severity: [sev1, sev2]
category: certificate
owner: security-team
signals:
  - tool: query_logs
    args: {service: "{{service}}", pattern: "x509|certificate|tls", minutes: 30}
    expect: "(?i)certificate has expired"
actions: []
verify: []
rollback: manual
---

# TLS certificate expired

There is **no safe automated action** here. Correct behaviour is to diagnose precisely and
escalate to a human with the evidence.

1. Confirm `x509: certificate has expired` in logs.
2. Identify the certificate (issuer, SANs, expiry) and its owner.
3. Renew via the certificate manager; check why auto-renewal failed.
