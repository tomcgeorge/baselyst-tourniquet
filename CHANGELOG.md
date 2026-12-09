# Changelog

## 0.1.0 (2026-12-09)

First public cut.

- The closed loop: investigate → propose → authorize → act → verify → learn, each stage a swappable protocol
- Evidence ledger with citation validation; untrusted-evidence envelope, injection heuristics, secret redaction
- Builtin YAML policy engine and an OPA adapter (fail closed); progressive trust store; hash-chained, fail-closed audit log
- Independent verifier with automatic rollback
- LLM providers: Claude (API, Bedrock, Vertex, Foundry), OpenAI-compatible, scripted
- Integrations: Prometheus, Loki, Kubernetes, AWS (CloudWatch, ECS), Azure Monitor, GitHub, Slack, Alertmanager, PagerDuty
- MCP server and client; Claude Code plugin (skills, MCP, guard hook)
- Deterministic simulator, 12 scenarios (dev/heldout, 2 injection), strict bench with noop and runbook baselines
