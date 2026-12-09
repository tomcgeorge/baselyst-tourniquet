# Adopting Tourniquet

Four ways in, from the lightest to the deepest:

| Path | You get | Effort |
|---|---|---|
| **Claude Code plugin** | Investigation skill and guard hook inside your existing Claude Code workflow | Minutes |
| **Library** | One module (ledger, policy, verifier, audit) inside *your* agent | An afternoon |
| **Tool** | `tourniquet serve` receiving Alertmanager/PagerDuty webhooks, in suggest mode | A day |
| **Template** | Fork it, own the loop, runbooks, policies and scenarios | Ongoing |

## Template checklist

1. Fork, then `uv sync --extra all`.
2. `uv run tourniquet init`: writes `tourniquet.yaml` and copies `runbooks/` and `policies/`.
3. Edit `tourniquet.yaml`:
   ```yaml
   project: payments-platform
   environment: production
   max_autonomy: 1          # suggest only, to start
   llm: {provider: anthropic, model: claude-opus-5-5}
   toolsets:
     - {kind: prometheus}
     - {kind: loki, options: {url: http://loki:3100}}
     - {kind: kubernetes, options: {namespace: payments}}
   action_packs: [kubernetes]
   verifier: {probe: prometheus, prometheus_url: http://prometheus:9090}
   approvals: {channel: slack, slack_channel: "#incidents"}
   ```
4. Rewrite the bundled runbooks for your top incidents, then run `tourniquet runbooks lint`.
5. Encode each recent postmortem as a scenario. This becomes your agent's regression suite.
6. Run `tourniquet serve` and point Alertmanager at `/webhooks/alertmanager`.
7. After a week of good postmortems, raise `max_autonomy` to `2`.

## Baselyst naming convention

Baselyst projects follow the pattern **`Baselyst <Noun>`**: a concrete, physical metaphor for the job. Repository names use `baselyst-<noun>`, the CLI is `<noun>`, and there is an optional two-letter alias (`tq`). Tourniquet stops the bleeding. Future siblings might be *Baselyst Stethoscope* (observability triage) or *Baselyst Splint* (config drift).
