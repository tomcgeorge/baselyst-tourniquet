"""Slack approvals: post a proposal with Approve/Deny buttons; the callback (served by
``tourniquet serve`` at ``/slack/actions``) writes the decision into the approval inbox. 🧪

Env: ``SLACK_BOT_TOKEN`` (chat:write) and ``SLACK_SIGNING_SECRET``.
"""

from __future__ import annotations

import os

from tourniquet.core.models import ActionProposal, Incident, PolicyDecision


class SlackNotifier:
    def __init__(self, channel: str, token: str | None = None) -> None:
        try:
            from slack_sdk import WebClient
        except ImportError as exc:  # pragma: no cover
            raise ImportError("pip install 'baselyst-tourniquet[slack]'") from exc
        self.channel = channel
        self.client = WebClient(token=token or os.environ.get("SLACK_BOT_TOKEN"))

    def notify(self, incident: Incident, proposal: ActionProposal, decision: PolicyDecision) -> None:
        d = incident.diagnosis
        text = (f"*{incident.alert.title}* (`{incident.alert.service}`, {incident.alert.severity.value})\n"
                f"*Diagnosis:* {d.root_cause if d else 'n/a'} ({d.confidence:.0%} confidence)\n"
                f"*Proposed:* `{proposal.action}` `{proposal.params}`\n"
                f"*Evidence:* {', '.join(proposal.evidence_ids)}\n*Policy:* {'; '.join(decision.reasons)}")
        self.client.chat_postMessage(
            channel=self.channel, text=f"Approval needed: {proposal.action}",
            blocks=[
                {"type": "section", "text": {"type": "mrkdwn", "text": text}},
                {"type": "actions", "elements": [
                    {"type": "button", "style": "primary", "text": {"type": "plain_text", "text": "Approve"},
                     "action_id": "tourniquet_approve", "value": proposal.id},
                    {"type": "button", "style": "danger", "text": {"type": "plain_text", "text": "Deny"},
                     "action_id": "tourniquet_deny", "value": proposal.id},
                ]},
            ],
        )


def verify_slack_signature(body: bytes, timestamp: str, signature: str) -> bool:
    from slack_sdk.signature import SignatureVerifier

    return SignatureVerifier(os.environ.get("SLACK_SIGNING_SECRET", "")).is_valid(body, timestamp, signature)
