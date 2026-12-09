"""Locate bundled data (runbooks, policies, scenarios) in a wheel or a repo checkout."""

from __future__ import annotations

from pathlib import Path

_REPO_LAYOUT = {"runbooks": "runbooks", "policies": "policies", "scenarios": "bench/scenarios"}


def bundled_dir(name: str) -> Path:
    here = Path(__file__).resolve()
    installed = here.parent / "_bundled" / name
    if installed.exists():
        return installed
    return here.parents[2] / _REPO_LAYOUT.get(name, name)
