# Roadmap & feature ideas

Status: ✅ done · 🔨 next · 💡 idea, contributions welcome

## v0.1 (this release)
- ✅ Six-stage loop, evidence ledger, hash-chained audit, policy (YAML + OPA), trust store
- ✅ Simulator, 12 scenarios, strict bench, noop + runbook baselines
- ✅ Claude (API / Bedrock / Vertex / Foundry), OpenAI-compatible local models
- ✅ Prometheus, Loki, Kubernetes, AWS (CloudWatch, ECS), Azure Monitor, GitHub, Slack, Alertmanager, PagerDuty
- ✅ MCP server + client, Claude Code plugin

## v0.2: measured
- 🔨 Publish Claude results on the held-out split (multiple seeds)
- 🔨 Batch API runner for cheap bench sweeps
- 🔨 OpenRCA / RCAEval / ITBench adapters
- 🔨 Azure actions (Container Apps revisions, AKS)
- 💡 Microsoft Teams approvals, Jira / ServiceNow incident sync

## v0.3: real clusters
- 🔨 `deploy/sandbox`: kind + OpenTelemetry Demo + kube-prometheus-stack + Loki + Chaos Mesh, as a one-command lab
- 💡 AWS Fault Injection Service and Azure Chaos Studio experiment packs
- 💡 Web console: incident timeline (Next.js + React Flow), approvals, trust dashboard
- 💡 GCP (Cloud Logging, Cloud Run)

## v0.4: smarter loop
- 💡 Claude Agent SDK runner and scheduled health sweeps
- 💡 Multi-agent investigation (specialists for logs, metrics and deploys) over A2A
- 💡 Terminal-capture → runbook generation (learn from what humans actually typed)
- 💡 Change-risk scoring from deploy diffs
- 💡 Counterfactual replays: "what would AUTO have done last month?"
