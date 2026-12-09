# Integrations

Install extras as needed: `uv sync --extra claude --extra aws --extra azure --extra kubernetes --extra slack --extra mcp --extra server`, or use `--extra all`.

## LLM providers (`llm:` in `tourniquet.yaml`, or `--responder` in the CLI)

| Responder spec | Notes |
|---|---|
| `claude:claude-opus-5-5` | Default. Adaptive thinking, strict tools, prompt caching, server-side fallbacks. Auth: `ant auth login` or `ANTHROPIC_API_KEY` |
| `bedrock:<model>` | Uses the AWS credential chain; set `aws_region` |
| `vertex:<model>` | Set `project_id` and `region` |
| `foundry:<model>` | Set `resource` |
| `ollama:<model>` | `http://localhost:11434/v1` |
| `openai:<base_url>@<model>` | Any OpenAI-compatible endpoint (vLLM, LM Studio…) |

## Evidence toolsets (`toolsets:`)

Each entry is `{kind: <name>, options: {...}}`:

```yaml
toolsets:
  - {kind: prometheus, options: {url: http://prometheus:9090}}
  - {kind: loki, options: {url: http://loki:3100}}
  - {kind: kubernetes, options: {namespace: shop}}
  - {kind: aws, options: {region: eu-west-2}}
  - {kind: azure, options: {workspace_id: <log-analytics-workspace-guid>}}
  - {kind: github, options: {repo: my-org/checkout}}
  - {kind: mcp, options: {command: npx, args: ["-y", "some-mcp-server"], allow: ["search_logs"]}}
```

| Kind | Tools | Options / auth |
|---|---|---|
| `prometheus` | `prometheus_query` | `url` (default: `verifier.prometheus_url`) |
| `loki` | `loki_query` | `url` |
| `kubernetes` | `k8s_get_pods`, `k8s_get_events`, `k8s_rollout_history` | `namespace`; the current kubeconfig context |
| `aws` | `aws_logs_insights`, `aws_cloudwatch_metric`, `aws_ecs_service` | `region`; the AWS credential chain |
| `azure` | `azure_log_analytics`, `azure_metrics` | `workspace_id`; `DefaultAzureCredential` |
| `github` | `github_deployments`, `github_recent_commits` | `repo`; `GITHUB_TOKEN` |
| `mcp` | Allow-listed tools from any stdio MCP server | `command`, `args`, `allow` |

## Action packs (`action_packs:`)

| Name | Actions |
|---|---|
| `kubernetes` | `scale_deployment`, `restart_deployment`, `rollback_release` (the same names as the sim, so runbooks and policies carry over unchanged) |
| `aws` | `aws_ecs_scale_service`, `aws_ecs_set_task_definition`, `aws_ecs_force_new_deployment` (the default policy requires approval for `aws_ecs_*`) |

## Intake

- **Alertmanager:** `POST /webhooks/alertmanager`. Labels `service`, `severity` and `symptoms` (comma-separated), plus optional `metric`, `threshold` and `op` for verification.
- **PagerDuty v3:** `POST /webhooks/pagerduty`. `incident.triggered` only.

## Approvals

`cli` (interactive), `inbox` (files under `state_dir/inbox`; decide with `tourniquet approve <id>`), `slack` (Block Kit Approve/Deny buttons; signature verified with `SLACK_SIGNING_SECRET`).

## MCP

- **Server:** `tourniquet mcp serve` (stdio) or `--http`. Tools: `investigate_alert` (dry-run), `run_sim_scenario`, `list_runbooks`, `policy_check`, `list_pending_approvals`, `get_incident_report`. It never executes changes.
- **Client:** list MCP servers under `toolsets` to use their tools as evidence. Only allow-listed tool names are exposed.

## OpenTelemetry

Install the `otel` extra and set `OTEL_EXPORTER_OTLP_ENDPOINT`. Stages emit spans with GenAI semantic-convention attributes.
