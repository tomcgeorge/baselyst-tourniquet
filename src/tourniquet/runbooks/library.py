"""Load, lint and search runbooks.

Retrieval in v0.1 is a transparent keyword/symptom scorer: easy to debug and good enough
for tens of runbooks. Swap in pgvector or another retriever by subclassing
``RunbookLibrary.search`` (see docs/extending.md).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from tourniquet.core.models import Alert
from tourniquet.runbooks.schema import Runbook
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)
_WORD = re.compile(r"[a-z0-9_]+")


def parse_runbook(text: str, path: str | None = None) -> Runbook:
    m = _FRONTMATTER.match(text.lstrip("﻿"))
    if not m:
        raise ValueError(f"{path or 'runbook'}: missing YAML frontmatter")
    meta: dict[str, Any] = yaml.safe_load(m.group(1)) or {}
    return Runbook(**meta, body=m.group(2).strip(), path=path)


class RunbookLibrary:
    def __init__(self, runbooks: list[Runbook] | None = None) -> None:
        self.runbooks: dict[str, Runbook] = {rb.id: rb for rb in runbooks or []}

    @classmethod
    def from_dir(cls, directory: str | Path) -> RunbookLibrary:
        d = Path(directory)
        books = [parse_runbook(p.read_text(encoding="utf-8"), str(p)) for p in sorted(d.glob("**/*.md"))
                 if p.name.lower() != "readme.md"]
        return cls(books)

    def get(self, rb_id: str) -> Runbook | None:
        return self.runbooks.get(rb_id)

    def all(self) -> list[Runbook]:
        return list(self.runbooks.values())

    def search(self, query: str, alert: Alert | None = None, k: int = 3) -> list[tuple[Runbook, float]]:
        q = set(_WORD.findall(query.lower()))
        if alert:
            q |= set(alert.symptoms) | set(_WORD.findall(alert.title.lower()))
        scored = []
        for rb in self.runbooks.values():
            if alert and not rb.applies_to(alert.service):
                continue
            text = f"{rb.title} {rb.category} {' '.join(rb.symptoms)} {rb.body}".lower()
            words = set(_WORD.findall(text))
            score = len(q & words) + 3 * len(q & set(rb.symptoms))
            if score:
                scored.append((rb, float(score)))
        return sorted(scored, key=lambda x: -x[1])[:k]

    def lint(self, action_names: list[str] | None = None, tool_names: list[str] | None = None) -> list[str]:
        """Return a list of problems (empty means clean)."""
        problems = []
        for rb in self.runbooks.values():
            where = rb.path or rb.id
            if not rb.verify and rb.actions:
                problems.append(f"{where}: has actions but no verify checks (recovery can't be proven)")
            for a in rb.actions:
                if action_names is not None and a.action not in action_names:
                    problems.append(f"{where}: action '{a.action}' is not in the action catalog")
            for s in rb.signals:
                if tool_names is not None and s.tool not in tool_names:
                    problems.append(f"{where}: signal tool '{s.tool}' is not registered")
        return problems


class SearchRunbooksTool(Tool):
    """Lets the investigator retrieve runbooks; results are evidence like any other read."""

    name = "search_runbooks"
    description = (
        "Search the team's runbooks by symptoms or keywords. Returns matching runbook ids, "
        "titles, the typed actions they allow and how recovery is verified."
    )
    input_schema = schema({"query": {"type": "string", "description": "Symptoms or keywords"}})

    def __init__(self, library: RunbookLibrary) -> None:
        self.library = library

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        hits = self.library.search(args.get("query", ""), ctx.alert)
        if not hits:
            return ToolOutput("No runbook matched. Propose actions only from the action catalog.", [])
        data = [
            {
                "id": rb.id,
                "title": rb.title,
                "category": rb.category,
                "score": score,
                "actions": [a.model_dump() for a in rb.actions],
                "verify": [c.name for c in rb.verify],
                "steps": rb.body[:800],
            }
            for rb, score in hits
        ]
        return ToolOutput(f"{len(hits)} runbook(s) matched: " + ", ".join(d["id"] for d in data), data)
