---
id: rb-db-connection-exhaustion
title: Database connection pool exhausted
services: ["*"]
symptoms: [db_connections_exhausted, error_rate_high, connection_errors]
severity: [sev1, sev2]
category: resource_leak
owner: data-platform
signals:
  - tool: query_logs
    args: {service: "{{service}}", pattern: "connection", minutes: 30}
    expect: "(?i)too many connections"
  - tool: get_service_topology
    args: {}
actions:
  - action: restart_deployment
    params: {service: "{{service}}"}
    when: The alerting service itself is holding the connections (often it is another client of the same database)
verify:
  - name: error rate under SLO
    metric: error_rate
    service: "{{service}}"
    op: "<"
    threshold: 0.02
    wait_seconds: 60
rollback: none
---

# Database connection pool exhausted

1. The service that alerts is often the **victim**. Find who holds the connections:
   check every client of the database (topology) for open connection counts.
2. Restart the client that is leaking connections, not the victim.
3. Verify the victim's error rate recovers.

The templated action restarts the alerting service. That is right only when it is the
leaker. An investigator that checks the other clients does better than this default.
