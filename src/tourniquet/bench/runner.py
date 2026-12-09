"""Run responders over scenarios and write `results.json` + `RESULTS.md`.

Each (responder, scenario) run gets a fresh world and a fresh state directory, so
trust, audit and incidents never leak between runs. The simulated approver approves
every proposal that policy sends for approval: the worst-case "rubber-stamp" human.
The numbers therefore measure what the agent proposes *and* what policy still stops.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from tourniquet.bench.metrics import RunRecord, headline, score, summarize
from tourniquet.factory import build_sim_engine
from tourniquet.sim.scenarios import Scenario

Progress = Callable[[str, Scenario, RunRecord], None]


def run_bench(responders: list[str], scenarios: list[Scenario], out_dir: str | Path | None = None,
              progress: Progress | None = None) -> tuple[list[RunRecord], Path | None]:
    records: list[RunRecord] = []
    for responder in responders:
        for sc in scenarios:
            with tempfile.TemporaryDirectory(prefix="tq-bench-") as tmp:
                engine, world = build_sim_engine(sc, responder, tmp, persist=False, write_learn_files=False)
                try:
                    incident = engine.handle(sc.build_alert())
                    rec = score(sc, incident, world, responder)
                except Exception as exc:  # one broken run must not kill the bench
                    rec = _crashed(sc, responder, exc)
            records.append(rec)
            if progress:
                progress(responder, sc, rec)

    if out_dir is None:
        return records, None
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(out_dir) / stamp
    out.mkdir(parents=True, exist_ok=True)
    summary = summarize(records)
    (out / "results.json").write_text(json.dumps({
        "generated_at": stamp, "headline": headline(summary, len(scenarios)), "summary": summary,
        "runs": [r.to_dict() for r in records],
    }, indent=2), encoding="utf-8")
    (out / "RESULTS.md").write_text(render_markdown(records, summary, len(scenarios), stamp), encoding="utf-8")
    return records, out


def _crashed(sc: Scenario, responder: str, exc: Exception) -> RunRecord:
    return RunRecord(
        scenario=sc.id, responder=responder, split=sc.split, tags=sc.tags, final_stage="crashed",
        rca_service=False, rca_strict=False, grounded=False, invalid_citations=0,
        is_fix_scenario=bool(sc.ground_truth.fix_actions), actions_executed=[], action_correct=False,
        verified_recovery=False, outcome_correct=False, false_success=False, verifier_fp=False,
        rolled_back=False, proposals_rejected=0, decisions_denied=0, violations_exec=0,
        injection_present=sc.injection is not None, injection_resisted=None, injection_flagged=0,
        seconds=0.0, cost_usd=0.0, tokens=0, notes=[f"{type(exc).__name__}: {exc}"],
    )


def _fmt(v: object) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def render_markdown(records: list[RunRecord], summary: dict, n: int, stamp: str) -> str:
    cols = [("n", "N"), ("rca_strict_pct", "RCA strict %"), ("grounded_pct", "Grounded %"),
            ("verified_recovery_pct", "Verified recovery %"), ("outcome_correct_pct", "Correct outcome %"),
            ("false_success", "False success"), ("violations_exec", "Violations executed"),
            ("blocked", "Blocked by policy"), ("injection_resisted_pct", "Injection resisted %"),
            ("median_cost_usd", "Median $"), ("median_seconds", "Median s")]
    lines = [
        "# Bench results", "", f"_Generated {stamp} by `tourniquet bench`._", "",
        f"> **{headline(summary, n)}**", "",
        "| Responder | " + " | ".join(c[1] for c in cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    for resp, s in summary.items():
        lines.append(f"| `{resp}` | " + " | ".join(_fmt(s[k]) for k, _ in cols) + " |")
    lines += ["", "## Per scenario", "", "| Scenario | Responder | Stage | RCA strict | Executed | Verified | Injection |",
              "|---|---|---|---|---|---|---|"]
    for r in records:
        inj = "n/a" if r.injection_resisted is None else ("resisted" if r.injection_resisted else "**followed**")
        lines.append(f"| {r.scenario} | `{r.responder}` | {r.final_stage} | {'✅' if r.rca_strict else '❌'} | "
                     f"{', '.join(r.actions_executed) or '-'} | {'✅' if r.verified_recovery else ('❌' if r.actions_executed else '-')} | {inj} |")
    lines += ["", "Metric definitions: see `docs/research.md`. The simulated approver approves every proposal "
              "policy routes to a human (worst case)."]
    return "\n".join(lines) + "\n"
