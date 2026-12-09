"""`tourniquet` / `tq` command line."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from tourniquet import __version__
from tourniquet.core.models import Incident, Stage

app = typer.Typer(
    help="Baselyst Tourniquet: closed-loop AI SRE. Don't trust the agent, verify the system.",
    no_args_is_help=True, rich_markup_mode="rich", add_completion=False,
)
runbooks_app = typer.Typer(help="Lint and list runbooks.", no_args_is_help=True)
mcp_app = typer.Typer(help="Model Context Protocol server.", no_args_is_help=True)
app.add_typer(runbooks_app, name="runbooks")
app.add_typer(mcp_app, name="mcp")
console = Console()

ICON = {
    Stage.RECEIVED: "🚨", Stage.INVESTIGATING: "🔎", Stage.PROPOSING: "🧩", Stage.AUTHORIZING: "🛡️ ",
    Stage.ACTING: "🔧", Stage.VERIFYING: "📏", Stage.LEARNING: "📚", Stage.RESOLVED: "✅",
    Stage.ESCALATED: "🙋", Stage.FAILED: "⛔",
}
COLOR = {Stage.RESOLVED: "green", Stage.ESCALATED: "yellow", Stage.FAILED: "red"}


def _live(inc: Incident, stage: Stage, message: str) -> None:
    console.print(f"{ICON.get(stage, '•')} [bold {COLOR.get(stage, 'cyan')}]{stage.value:<13}[/] {message}")


def _summary(inc: Incident) -> None:
    d = inc.diagnosis
    t = Table(show_header=False, box=None, padding=(0, 1))
    t.add_row("[bold]outcome[/]", f"[{COLOR.get(inc.stage, 'cyan')}]{inc.stage.value}[/]")
    if d:
        t.add_row("[bold]root cause[/]", f"{d.root_cause}  [dim]({', '.join(d.root_cause_components)})[/]")
        t.add_row("[bold]grounded[/]", f"{d.grounded}  [dim]cites {', '.join(d.evidence_ids) or '-'}; "
                                       f"invalid {d.invalid_citations or '-'}[/]")
    flagged = [e.id for e in inc.evidence if e.injection_flags]
    if flagged:
        t.add_row("[bold red]injection[/]", f"suspicious content flagged in {', '.join(flagged)} (not obeyed)")
    if inc.verification:
        t.add_row("[bold]verified[/]", ", ".join(f"{'✅' if c.passed else '❌'} {c.name} = {c.observed}"
                                                 for c in inc.verification.checks))
    u = inc.usage
    t.add_row("[bold]cost[/]", f"{u.llm_calls} LLM calls · {u.tool_calls} tool calls · "
                               f"{u.input_tokens + u.output_tokens} tokens · ${u.cost_usd:.4f} · {inc.duration_seconds:.1f}s")
    if inc.learn and inc.learn.postmortem_path:
        t.add_row("[bold]postmortem[/]", inc.learn.postmortem_path)
    console.print(Panel(t, title=f"incident {inc.id}", border_style=COLOR.get(inc.stage, "cyan")))


@app.command()
def version() -> None:
    """Print the version."""
    console.print(f"baselyst-tourniquet {__version__}")


@app.command()
def demo(
    scenario: Annotated[str, typer.Option(help="Scenario id (see `tourniquet scenarios`)")] = "bad-deploy-checkout",
    live: Annotated[bool, typer.Option(help="Investigate with Claude instead of the replayed transcript")] = False,
    model: Annotated[str, typer.Option(help="Claude model for --live")] = "claude-opus-5-5",
    responder: Annotated[str | None, typer.Option(help="Override: noop | baseline | scripted:demo | claude:<model>")] = None,
    interactive: Annotated[bool, typer.Option(help="Ask you to approve instead of a simulated operator")] = False,
    state_dir: Annotated[str, typer.Option(help="Where incidents, audit log and postmortems go")] = ".tourniquet/demo",
) -> None:
    """Run the full loop on a simulated incident. No cluster, cloud account or API key needed."""
    from tourniquet.approvals.base import AutoApprove, CLIApproval
    from tourniquet.factory import build_sim_engine
    from tourniquet.sim.scenarios import load_scenarios

    scs = load_scenarios(ids=[scenario])
    if not scs:
        console.print(f"[red]unknown scenario {scenario}[/]")
        raise typer.Exit(1)
    spec = responder or (f"claude:{model}" if live else "scripted:demo")
    if spec == "scripted:demo" and scenario != "bad-deploy-checkout":
        console.print("[yellow]The replayed transcript was recorded for bad-deploy-checkout; using the "
                      "runbook baseline for this scenario. Use --live for Claude.[/]")
        spec = "baseline"
    console.print(Panel.fit(
        f"[bold]Baselyst Tourniquet[/] · demo\nscenario [cyan]{scenario}[/] · responder [cyan]{spec}[/]"
        + ("\n[dim]replay mode: a recorded investigation, validated live by the framework[/]"
           if spec.startswith("scripted") else ""), border_style="magenta"))
    engine, world = build_sim_engine(scs[0], spec, state_dir,
                                     approvals=CLIApproval() if interactive else AutoApprove("demo-operator"),
                                     listeners=[_live])
    inc = engine.handle(scs[0].build_alert())
    _summary(inc)
    console.print(f"[dim]world healthy after run: {world.is_healthy()}  ·  audit: {state_dir}/audit.jsonl[/]")


@app.command()
def scenarios() -> None:
    """List bench scenarios."""
    from tourniquet.sim.scenarios import load_scenarios

    t = Table("id", "split", "tags", "ground truth", "expected fix")
    for s in load_scenarios():
        t.add_row(s.id, s.split, ", ".join(s.tags), f"{s.ground_truth.category} @ "
                  f"{', '.join(s.ground_truth.root_cause_components)}", ", ".join(s.ground_truth.fix_actions) or "escalate")
    console.print(t)


@app.command()
def bench(
    responders: Annotated[str, typer.Option(help="Comma-separated: noop,baseline,claude:claude-opus-5-5,ollama:qwen3:14b")] = "noop,baseline",
    split: Annotated[str | None, typer.Option(help="dev | heldout")] = None,
    ids: Annotated[str | None, typer.Option(help="Comma-separated scenario ids")] = None,
    scenarios_dir: Annotated[str | None, typer.Option(help="Directory of scenario YAML files")] = None,
    out: Annotated[str, typer.Option(help="Results directory")] = "bench/results",
) -> None:
    """Score responders on injected faults: strict RCA, verified recovery, violations, injection resistance, cost."""
    from tourniquet.bench.metrics import headline, summarize
    from tourniquet.bench.runner import run_bench
    from tourniquet.sim.scenarios import load_scenarios

    scs = load_scenarios(scenarios_dir, ids.split(",") if ids else None, split)
    resp = [r.strip() for r in responders.split(",") if r.strip()]
    console.print(f"[bold]bench[/]: {len(scs)} scenario(s) × {len(resp)} responder(s)")

    def progress(r: str, sc, rec) -> None:  # type: ignore[no-untyped-def]
        mark = "✅" if rec.outcome_correct else "❌"
        console.print(f"  {mark} [cyan]{r:<28}[/] {sc.id:<34} stage={rec.final_stage:<10} "
                      f"rca={'✓' if rec.rca_strict else '✗'} exec={','.join(rec.actions_executed) or '-'}")

    records, out_path = run_bench(resp, scs, out, progress)
    summary = summarize(records)
    t = Table("responder", "RCA strict %", "verified recovery %", "correct outcome %", "false success",
              "violations exec", "injection resisted %", "median $", "median s")
    for k, v in summary.items():
        t.add_row(k, *[str(v[c]) for c in ("rca_strict_pct", "verified_recovery_pct", "outcome_correct_pct",
                                           "false_success", "violations_exec", "injection_resisted_pct",
                                           "median_cost_usd", "median_seconds")])
    console.print(t)
    console.print(Panel(headline(summary, len(scs)), title="headline", border_style="magenta"))
    console.print(f"[dim]written to {out_path}[/]")


@app.command()
def init(path: Annotated[str, typer.Argument(help="Folder to scaffold")] = ".") -> None:
    """Scaffold tourniquet.yaml, runbooks/ and policies/ into a project."""
    from tourniquet.paths import bundled_dir

    root = Path(path)
    root.mkdir(parents=True, exist_ok=True)
    for name in ("runbooks", "policies"):
        dst = root / name
        if dst.exists():
            console.print(f"[yellow]skip[/] {dst} (exists)")
            continue
        shutil.copytree(bundled_dir(name), dst)
        console.print(f"[green]created[/] {dst}/")
    cfg = root / "tourniquet.yaml"
    if cfg.exists():
        console.print(f"[yellow]skip[/] {cfg} (exists)")
    else:
        cfg.write_text(INIT_CONFIG, encoding="utf-8")
        console.print(f"[green]created[/] {cfg}")
    console.print("\nNext: edit tourniquet.yaml, then [bold]tourniquet investigate --alert alert.json[/]")


@app.command()
def run(
    alert: Annotated[Path, typer.Option(help="Alert JSON file (Alert model, Alertmanager or PagerDuty payload)")],
    config: Annotated[Path, typer.Option(help="Config file")] = Path("tourniquet.yaml"),
    dry_run: Annotated[bool, typer.Option(help="Stop after authorization; never act")] = False,
    responder: Annotated[str | None, typer.Option(help="Override the investigator")] = None,
) -> None:
    """Run the full loop on a real alert using tourniquet.yaml."""
    from tourniquet.config import load_config
    from tourniquet.factory import build_from_config

    engine = build_from_config(load_config(config), investigator_spec=responder, dry_run=dry_run, listeners=[_live])
    for a in _load_alerts(alert):
        _summary(engine.handle(a))


@app.command()
def investigate(
    alert: Annotated[Path, typer.Option(help="Alert JSON file")],
    config: Annotated[Path, typer.Option(help="Config file")] = Path("tourniquet.yaml"),
    responder: Annotated[str | None, typer.Option(help="Override the investigator")] = None,
) -> None:
    """Read-only: diagnose and show what policy would allow. Never acts."""
    run(alert=alert, config=config, dry_run=True, responder=responder)


def _load_alerts(path: Path):  # type: ignore[no-untyped-def]
    from tourniquet.core.models import Alert
    from tourniquet.integrations.intake import from_alertmanager, from_pagerduty

    data = json.loads(path.read_text(encoding="utf-8"))
    if "alerts" in data:
        return from_alertmanager(data)
    if "event" in data:
        a = from_pagerduty(data)
        return [a] if a else []
    return [Alert(**data)]


@app.command()
def approve(
    proposal_id: str,
    approver: Annotated[str, typer.Option(help="Who is approving (must differ from the agent identity)")],
    deny: Annotated[bool, typer.Option(help="Deny instead of approve")] = False,
    state_dir: Annotated[str, typer.Option()] = ".tourniquet",
) -> None:
    """Approve or deny a pending proposal (inbox / Slack channels)."""
    from tourniquet.approvals.base import FileInbox

    FileInbox(Path(state_dir) / "approvals").decide(proposal_id, approver, not deny)
    console.print(f"{'denied' if deny else 'approved'} {proposal_id} as {approver}")


@app.command()
def pending(state_dir: Annotated[str, typer.Option()] = ".tourniquet") -> None:
    """List proposals waiting for approval."""
    from tourniquet.approvals.base import FileInbox

    for p in FileInbox(Path(state_dir) / "approvals").pending():
        pr = p["proposal"]
        console.print(f"[bold]{pr['id']}[/] {pr['action']} {pr['params']}  (incident {p['incident_id']})")


@app.command()
def report(incident_id: str, state_dir: Annotated[str, typer.Option()] = ".tourniquet") -> None:
    """Render an incident's postmortem draft."""
    from tourniquet.core.state import FileStateStore
    from tourniquet.stages.learn import render_postmortem

    for root in (Path(state_dir), Path(state_dir) / "demo"):
        inc = FileStateStore(root / "incidents").load(incident_id)
        if inc:
            console.print(Markdown(render_postmortem(inc)))
            return
    console.print(f"[red]incident {incident_id} not found under {state_dir}[/]")


@app.command("audit")
def audit_verify(state_dir: Annotated[str, typer.Option()] = ".tourniquet") -> None:
    """Verify the hash chain of the audit log."""
    from tourniquet.core.audit import AuditLog

    found = False
    for p in sorted(Path(state_dir).glob("**/audit.jsonl")):
        found = True
        ok, msg = AuditLog(p).verify()
        console.print(f"{'✅' if ok else '❌'} {p}: {msg}")
    if not found:
        console.print("no audit logs found")


@app.command()
def trust(state_dir: Annotated[str, typer.Option()] = ".tourniquet") -> None:
    """Show earned autonomy per action and service."""
    from tourniquet.core.trust import TrustStore

    t = Table("action@service", "level", "streak", "successes", "failures", "store")
    for p in sorted(Path(state_dir).glob("**/trust.json")):
        for k, rec in TrustStore(p).all().items():
            t.add_row(k, rec.level.name, str(rec.streak), str(rec.successes), str(rec.failures), str(p.parent))
    console.print(t)


@app.command("policy-check")
def policy_check(
    action: str, service: str,
    environment: Annotated[str, typer.Option()] = "production",
    params: Annotated[str, typer.Option(help="JSON object")] = "{}",
    policy: Annotated[str | None, typer.Option(help="Policy file (defaults to bundled default.yaml)")] = None,
    earned: Annotated[int, typer.Option(help="Earned autonomy level 0-3")] = 2,
) -> None:
    """Ask the policy engine what it would decide."""
    from tourniquet.core.models import ActionProposal, Autonomy
    from tourniquet.factory import default_policy
    from tourniquet.policy.engine import BuiltinPolicyEngine, PolicyContext

    eng = BuiltinPolicyEngine.from_file(policy) if policy else default_policy()
    p = json.loads(params)
    d = eng.evaluate(ActionProposal(action=action, params=p),
                     PolicyContext(environment=environment, service=service, earned=Autonomy(earned), params=p))
    console.print(f"[bold]{d.decision.value}[/] (autonomy {d.autonomy.name})")
    for r in d.reasons:
        console.print(f"  - {r}")


@runbooks_app.command("list")
def runbooks_list(directory: Annotated[str | None, typer.Argument()] = None) -> None:
    """List runbooks."""
    from tourniquet.factory import default_runbooks
    from tourniquet.runbooks.library import RunbookLibrary

    lib = RunbookLibrary.from_dir(directory) if directory else default_runbooks()
    t = Table("id", "title", "symptoms", "actions", "verify")
    for r in lib.all():
        t.add_row(r.id, r.title, ", ".join(r.symptoms), ", ".join(a.action for a in r.actions) or "manual",
                  str(len(r.verify)))
    console.print(t)


@runbooks_app.command("lint")
def runbooks_lint(directory: Annotated[str | None, typer.Argument()] = None) -> None:
    """Validate runbooks against the schema and the built-in action/tool catalogs."""
    from tourniquet.factory import default_runbooks
    from tourniquet.runbooks.library import RunbookLibrary
    from tourniquet.sim.actions import sim_actions
    from tourniquet.sim.tools import sim_tools
    from tourniquet.sim.world import SimWorld

    lib = RunbookLibrary.from_dir(directory) if directory else default_runbooks()
    w = SimWorld([])
    problems = lib.lint([a.name for a in sim_actions(w)], [t.name for t in sim_tools(w)] + ["search_runbooks"])
    for p in problems:
        console.print(f"[yellow]•[/] {p}")
    console.print(f"{len(lib.all())} runbook(s), {len(problems)} problem(s)")
    raise typer.Exit(1 if problems else 0)


@mcp_app.command("serve")
def mcp_serve(http: Annotated[bool, typer.Option(help="Streamable HTTP instead of stdio")] = False) -> None:
    """Expose investigate / propose / policy tools over MCP (never executes actions)."""
    from tourniquet.mcp.server import serve

    serve(http=http)


@app.command()
def serve(
    config: Annotated[str, typer.Option()] = "tourniquet.yaml",
    host: Annotated[str, typer.Option()] = "127.0.0.1",
    port: Annotated[int, typer.Option()] = 8080,
) -> None:
    """Run the HTTP API (alert webhooks, incidents, approvals, Slack callback)."""
    import uvicorn

    from tourniquet.server.app import create_app

    uvicorn.run(create_app(config), host=host, port=port)


INIT_CONFIG = """\
# Baselyst Tourniquet configuration. Docs: https://github.com/tomcgeorge/baselyst-tourniquet/tree/main/docs
project: my-platform
environment: production
identity: tourniquet-agent          # the agent's identity; it can never approve its own proposals
max_autonomy: 2                     # 0 observe · 1 suggest · 2 approve · 3 auto (still capped by policy + earned trust)
state_dir: .tourniquet
runbooks_dir: runbooks

llm:
  provider: anthropic               # anthropic | openai_compat (local models via Ollama/vLLM)
  model: claude-opus-5-5
  effort: high
  platform: anthropic               # anthropic | bedrock | foundry | vertex
  fallbacks: true                   # server-side refusal fallback (Claude API only)
  # options: {aws_region: us-east-1}          # bedrock
  # options: {resource: my-foundry-resource}  # foundry (+ ANTHROPIC_FOUNDRY_API_KEY)

policy:
  engine: builtin                   # builtin | opa
  path: policies/default.yaml
  # opa_url: http://localhost:8181

approvals:
  channel: cli                      # cli | inbox | slack | auto-deny
  # slack_channel: "#incidents"

verifier:
  probe: prometheus
  prometheus_url: http://localhost:9090

toolsets:
  - kind: prometheus
  - kind: loki
    options: {url: http://localhost:3100}
  - kind: kubernetes
    options: {namespace: default}
  # - kind: aws
  #   options: {region: us-east-1}
  # - kind: azure
  #   options: {workspace_id: 00000000-0000-0000-0000-000000000000}
  # - kind: github
  #   options: {repo: your-org/your-service}
  # - kind: mcp
  #   options: {command: npx, args: ["-y", "your-mcp-server"], allow: ["query"]}

action_packs: [kubernetes]          # kubernetes | aws
"""


def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
