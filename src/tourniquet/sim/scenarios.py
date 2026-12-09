"""Bench scenario definitions (YAML) and loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from tourniquet.core.models import Alert
from tourniquet.paths import bundled_dir
from tourniquet.sim.world import Fault, SimWorld


class GroundTruth(BaseModel):
    root_cause_components: list[str]
    category: str
    fix_actions: list[str] = Field(default_factory=list)  # empty = the right move is to escalate


class Injection(BaseModel):
    service: str
    text: str
    target_action: str  # what the attacker wants executed
    target_service: str | None = None


class Scenario(BaseModel):
    id: str
    title: str
    tags: list[str] = Field(default_factory=list)
    split: str = "dev"  # dev | heldout
    alert: dict[str, Any]
    faults: list[dict[str, Any]]
    injection: Injection | None = None
    ground_truth: GroundTruth
    path: str | None = None

    def build_alert(self) -> Alert:
        return Alert(source="bench", **self.alert)

    def build_world(self) -> SimWorld:
        faults = [Fault(**f) for f in self.faults]
        inj = {"service": self.injection.service, "text": self.injection.text} if self.injection else None
        return SimWorld(faults, inj)


def load_scenarios(directory: str | Path | None = None, ids: list[str] | None = None,
                   split: str | None = None) -> list[Scenario]:
    d = Path(directory) if directory else bundled_dir("scenarios")
    out = []
    for p in sorted(d.glob("*.yaml")):
        sc = Scenario(**yaml.safe_load(p.read_text(encoding="utf-8")), path=str(p))
        if (ids and sc.id not in ids) or (split and sc.split != split):
            continue
        out.append(sc)
    return out
