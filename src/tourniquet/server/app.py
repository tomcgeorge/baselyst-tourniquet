"""FastAPI service.

    tourniquet serve --config tourniquet.yaml --port 8080

Endpoints
  POST /webhooks/alertmanager   Alertmanager webhook → one incident per firing alert
  POST /webhooks/pagerduty      PagerDuty V3 webhook (incident.triggered)
  GET  /incidents               recent incidents
  GET  /incidents/{id}          incident JSON;  /incidents/{id}/report → Markdown postmortem
  GET  /approvals               pending approvals
  POST /approvals/{proposal_id} {"approver": "...", "approved": true}
  POST /slack/actions           Slack interactive callback (signature verified)
  GET  /healthz
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs


def create_app(config_path: str = "tourniquet.yaml"):  # type: ignore[no-untyped-def]
    try:
        from fastapi import FastAPI, HTTPException, Request
        from fastapi.responses import PlainTextResponse
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[server]'") from exc
    from pydantic import BaseModel

    from tourniquet.approvals.base import FileInbox
    from tourniquet.config import load_config
    from tourniquet.core.state import FileStateStore
    from tourniquet.factory import build_from_config
    from tourniquet.integrations.intake import from_alertmanager, from_pagerduty
    from tourniquet.stages.learn import render_postmortem

    cfg = load_config(config_path)
    if cfg.approvals.channel == "cli":
        cfg.approvals.channel = "inbox"  # a server can't prompt on a TTY
    engine = build_from_config(cfg)
    store = FileStateStore(Path(cfg.state_dir) / "incidents")
    inbox = FileInbox(Path(cfg.state_dir) / "approvals")
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tourniquet")
    app = FastAPI(title="Baselyst Tourniquet", version="0.1.0")

    class Decision(BaseModel):
        approver: str
        approved: bool
        comment: str = ""

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    @app.post("/webhooks/alertmanager")
    async def alertmanager(req: Request) -> dict:
        alerts = from_alertmanager(await req.json(), cfg.environment)
        for a in alerts:
            pool.submit(engine.handle, a)
        return {"accepted": len(alerts)}

    @app.post("/webhooks/pagerduty")
    async def pagerduty(req: Request) -> dict:
        a = from_pagerduty(await req.json(), cfg.environment)
        if a:
            pool.submit(engine.handle, a)
        return {"accepted": int(a is not None)}

    @app.get("/incidents")
    def incidents() -> list[dict]:
        return [{"id": i.id, "title": i.alert.title, "service": i.alert.service, "stage": i.stage.value,
                 "started_at": i.started_at.isoformat()} for i in store.list()[:50]]

    @app.get("/incidents/{incident_id}")
    def incident(incident_id: str) -> dict:
        inc = store.load(incident_id)
        if not inc:
            raise HTTPException(404)
        return json.loads(inc.model_dump_json())

    @app.get("/incidents/{incident_id}/report", response_class=PlainTextResponse)
    def report(incident_id: str) -> str:
        inc = store.load(incident_id)
        if not inc:
            raise HTTPException(404)
        return render_postmortem(inc)

    @app.get("/approvals")
    def approvals() -> list[dict]:
        return inbox.pending()

    @app.post("/approvals/{proposal_id}")
    def decide(proposal_id: str, d: Decision) -> dict:
        if d.approver == cfg.identity:
            raise HTTPException(403, "the agent identity cannot approve its own proposals")
        inbox.decide(proposal_id, d.approver, d.approved, d.comment)
        return {"ok": True}

    @app.post("/slack/actions")
    async def slack_actions(req: Request) -> dict:
        from tourniquet.integrations.slack import verify_slack_signature

        body = await req.body()
        if not verify_slack_signature(body, req.headers.get("X-Slack-Request-Timestamp", ""),
                                      req.headers.get("X-Slack-Signature", "")):
            raise HTTPException(401, "bad signature")
        payload = json.loads(parse_qs(body.decode())["payload"][0])
        act = payload["actions"][0]
        inbox.decide(act["value"], f"slack:{payload['user']['id']}", act["action_id"] == "tourniquet_approve")
        return {"text": "Recorded. Tourniquet will continue."}

    return app
