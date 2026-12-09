"""GitHub: recent deployments/commits (change correlation) and runbook-update PRs. 🧪

Token: ``GITHUB_TOKEN`` (fine-grained, contents:read for tools; contents:write +
pull_requests:write only for the learner's PR helper).
"""

from __future__ import annotations

import base64
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema

API = "https://api.github.com"


def _headers() -> dict[str, str]:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if tok := os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {tok}"
    return h


class GitHubDeployments(Tool):
    name = "github_deployments"
    description = "Recent GitHub deployments for an environment (who shipped what, when)."
    input_schema = schema({"environment": {"type": "string", "description": "e.g. production"}})

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        r = httpx.get(f"{API}/repos/{self.repo}/deployments", headers=_headers(),
                      params={"environment": args["environment"], "per_page": 10}, timeout=10)
        r.raise_for_status()
        rows = [{"sha": d["sha"][:10], "ref": d["ref"], "created_at": d["created_at"],
                 "creator": (d.get("creator") or {}).get("login")} for d in r.json()]
        return ToolOutput(f"{len(rows)} deployment(s) to {args['environment']} in {self.repo}", rows)


class GitHubCommits(Tool):
    name = "github_recent_commits"
    description = "Commits on the default branch in the last N minutes."
    input_schema = schema({"minutes": {"type": "integer"}})

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        since = (datetime.now(UTC) - timedelta(minutes=int(args.get("minutes", 120)))).isoformat()
        r = httpx.get(f"{API}/repos/{self.repo}/commits", headers=_headers(),
                      params={"since": since, "per_page": 20}, timeout=10)
        r.raise_for_status()
        rows = [{"sha": c["sha"][:10], "message": c["commit"]["message"].splitlines()[0][:120],
                 "author": c["commit"]["author"]["name"], "date": c["commit"]["author"]["date"]} for c in r.json()]
        return ToolOutput(f"{len(rows)} commit(s) since {since[:16]}", rows)


def github_tools(repo: str) -> list[Tool]:
    return [GitHubDeployments(repo), GitHubCommits(repo)]


def open_runbook_pr(repo: str, path: str, content: str, title: str, body: str, base: str = "main") -> str:
    """Create a branch, commit one file and open a PR. Returns the PR URL."""
    h = _headers()
    with httpx.Client(base_url=API, headers=h, timeout=15) as c:
        sha = c.get(f"/repos/{repo}/git/ref/heads/{base}").raise_for_status().json()["object"]["sha"]
        branch = f"tourniquet/runbook-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        c.post(f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha}).raise_for_status()
        existing = c.get(f"/repos/{repo}/contents/{path}", params={"ref": base})
        payload: dict[str, Any] = {"message": title, "branch": branch,
                                   "content": base64.b64encode(content.encode()).decode()}
        if existing.status_code == 200:
            payload["sha"] = existing.json()["sha"]
        c.put(f"/repos/{repo}/contents/{path}", json=payload).raise_for_status()
        pr = c.post(f"/repos/{repo}/pulls", json={"title": title, "head": branch, "base": base, "body": body})
        return pr.raise_for_status().json()["html_url"]
