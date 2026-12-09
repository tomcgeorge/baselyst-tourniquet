# Tourniquet for Claude Code

| Piece | What it does |
|---|---|
| `skills/investigate-incident` | The verification-first investigation workflow: cite evidence, look upstream, propose and policy-check, define "fixed" |
| `skills/write-runbook` | Authors lint-clean runbooks-as-code |
| `.mcp.json` | Starts `tourniquet mcp serve`: investigate (dry-run), run sim scenarios, list runbooks, policy check, pending approvals, reports. **No tool executes changes.** |
| `hooks/guard.py` | A `PreToolUse` hook on Bash that blocks `kubectl delete`, scale-to-zero, `terraform … -auto-approve`, cloud deletes, destructive SQL, `curl … \| sh` and force pushes |

## Install

The MCP server needs the `tourniquet` CLI on your PATH:

```bash
uv tool install "baselyst-tourniquet[mcp] @ git+https://github.com/tomcgeorge/baselyst-tourniquet"
```

Then, in Claude Code:

```text
/plugin marketplace add tomcgeorge/baselyst-tourniquet
/plugin install tourniquet@baselyst
```

The guard hook runs with `python` (standard library only). Where Python is installed as `python3`, edit `hooks/hooks.json`.

## Try it

```text
> Our checkout service is throwing 5xx since 10:02. Here's the alert: {...}
```

Claude uses `investigate-incident`, calls the Tourniquet MCP tools and returns a cited diagnosis with a policy-checked proposal. If it tries `kubectl delete pod …` along the way, the guard blocks it.
