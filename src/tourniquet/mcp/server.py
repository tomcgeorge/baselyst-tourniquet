"""Tourniquet as an MCP server.

    tourniquet mcp serve            # stdio (Claude Code / Claude Desktop / Cursor)
    tourniquet mcp serve --http     # streamable HTTP

Deliberately **read/propose only**: an MCP client can investigate, see proposals and
policy decisions, and list pending approvals, but nothing exposed here executes an
action. Execution stays behind the policy engine and a human approval channel.
"""

from __future__ import annotations

import json
from pathlib import Path


def build_server():  # type: ignore[no-untyped-def]
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[mcp]'") from exc

    from tourniquet.approvals.base import AutoDeny, FileInbox
    from tourniquet.config import load_config
    from tourniquet.core.models import ActionProposal, Alert, Autonomy, Severity
    from tourniquet.factory import (
        build_from_config,
        build_sim_engine,
        default_policy,
        default_runbooks,
    )
    from tourniquet.policy.engine import PolicyContext
    from tourniquet.sim.scenarios import load_scenarios
    from tourniquet.stages.learn import render_postmortem

    mcp = FastMCP("baselyst-tourniquet")
    cfg_path = Path("tourniquet.yaml")

    @mcp.tool()
    def investigate_alert(title: str, service: str, severity: str = "sev2", symptoms: list[str] | None = None,
                          description: str = "") -> str:
        """Investigate an alert read-only using the tools in tourniquet.yaml. Returns a cited diagnosis,
        proposed actions and the policy decision for each. Never executes anything."""
        if not cfg_path.exists():
            return "No tourniquet.yaml in the working directory. Run `tourniquet init`, or try run_sim_scenario."
        engine = build_from_config(load_config(cfg_path), dry_run=True)
        engine.authorizer.approvals = AutoDeny()  # type: ignore[attr-defined]
        inc = engine.handle(Alert(source="mcp", title=title, service=service, severity=Severity(severity),
                                  symptoms=symptoms or [], description=description))
        return render_postmortem(inc)

    @mcp.tool()
    def run_sim_scenario(scenario_id: str = "bad-deploy-checkout", responder: str = "baseline") -> str:
        """Run one bench scenario end to end in the simulator (safe: nothing real is touched).
        responder: noop | baseline | scripted:demo | claude:<model>."""
        scs = load_scenarios(ids=[scenario_id])
        if not scs:
            return f"unknown scenario. Available: {', '.join(s.id for s in load_scenarios())}"
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            engine, _ = build_sim_engine(scs[0], responder, tmp, persist=False, write_learn_files=False)
            return render_postmortem(engine.handle(scs[0].build_alert()))

    @mcp.tool()
    def list_runbooks() -> str:
        """List runbooks with their symptoms, allowed actions and verification checks."""
        rb_dir = load_config(cfg_path).runbooks_dir if cfg_path.exists() else None
        from tourniquet.runbooks.library import RunbookLibrary

        lib = RunbookLibrary.from_dir(rb_dir) if rb_dir else default_runbooks()
        return json.dumps([{"id": r.id, "title": r.title, "symptoms": r.symptoms,
                            "actions": [a.action for a in r.actions], "verify": [c.name for c in r.verify]}
                           for r in lib.all()], indent=2)

    @mcp.tool()
    def policy_check(action: str, service: str, environment: str = "production", params_json: str = "{}") -> str:
        """Ask the policy engine what it would decide for an action (assuming APPROVE-level trust)."""
        params = json.loads(params_json or "{}")
        d = default_policy().evaluate(ActionProposal(action=action, params=params),
                                      PolicyContext(environment=environment, service=service,
                                                    earned=Autonomy.APPROVE, params=params))
        return d.model_dump_json(indent=2)

    @mcp.tool()
    def list_pending_approvals() -> str:
        """Proposals waiting for a human decision (decide with `tourniquet approve`)."""
        state = load_config(cfg_path).state_dir if cfg_path.exists() else ".tourniquet"
        return json.dumps(FileInbox(Path(state) / "approvals").pending(), indent=2, default=str)

    @mcp.tool()
    def get_incident_report(incident_id: str) -> str:
        """Postmortem-style report for a past incident."""
        from tourniquet.core.state import FileStateStore

        state = load_config(cfg_path).state_dir if cfg_path.exists() else ".tourniquet"
        inc = FileStateStore(Path(state) / "incidents").load(incident_id)
        return render_postmortem(inc) if inc else f"incident {incident_id} not found"

    return mcp


def serve(http: bool = False) -> None:
    server = build_server()
    server.run(transport="streamable-http" if http else "stdio")
