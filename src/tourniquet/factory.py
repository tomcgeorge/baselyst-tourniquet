"""Assemble a loop from parts. Use these helpers, or wire stages yourself (see examples/)."""

from __future__ import annotations

from pathlib import Path

from tourniquet.actions.base import ActionRegistry
from tourniquet.approvals.base import (
    ApprovalChannel,
    AutoApprove,
    AutoDeny,
    CLIApproval,
    FileInbox,
    InboxApproval,
)
from tourniquet.config import TourniquetConfig
from tourniquet.core.audit import AuditLog
from tourniquet.core.models import Autonomy
from tourniquet.core.state import FileStateStore, MemoryStateStore
from tourniquet.core.trust import TrustStore
from tourniquet.engine import Listener, LoopOptions, Tourniquet
from tourniquet.llm import build_provider
from tourniquet.paths import bundled_dir
from tourniquet.policy.engine import BuiltinPolicyEngine, PolicyEngine
from tourniquet.policy.opa import OPAPolicyEngine
from tourniquet.runbooks.library import RunbookLibrary, SearchRunbooksTool
from tourniquet.stages.act import ActionExecutor
from tourniquet.stages.authorize import Authorizer
from tourniquet.stages.base import InvestigatorStage
from tourniquet.stages.baselines import NoOpInvestigator, RunbookBaselineInvestigator
from tourniquet.stages.investigate import LLMInvestigator
from tourniquet.stages.learn import Learner
from tourniquet.stages.propose import RunbookProposer
from tourniquet.stages.verify import Probe, Verifier
from tourniquet.tools.base import ToolRegistry

RESPONDER_HELP = (
    "noop | baseline | scripted:demo | claude:<model> | bedrock:<model> | foundry:<model> | "
    "vertex:<model> | ollama:<model> | openai:<base_url>@<model>"
)


def make_investigator(spec: str, tools: ToolRegistry, actions: ActionRegistry,
                      runbooks: RunbookLibrary) -> InvestigatorStage:
    kind, _, arg = spec.partition(":")
    if kind == "noop":
        return NoOpInvestigator()
    if kind == "baseline":
        return RunbookBaselineInvestigator(runbooks, tools)
    if kind == "scripted":
        from tourniquet.llm.scripted import ScriptedProvider
        from tourniquet.sim.demo_script import DEMO_TURNS

        return LLMInvestigator(ScriptedProvider(DEMO_TURNS, model="replay:demo"), tools, actions)
    if kind in ("claude", "bedrock", "foundry", "vertex"):
        platform = "anthropic" if kind == "claude" else kind
        provider = build_provider({"provider": "anthropic", "model": arg or "claude-opus-5-5", "platform": platform})
        return LLMInvestigator(provider, tools, actions)
    if kind == "ollama":
        provider = build_provider({"provider": "openai_compat", "model": arg, "base_url": "http://localhost:11434/v1"})
        return LLMInvestigator(provider, tools, actions)
    if kind == "openai":
        base_url, _, model = arg.rpartition("@")
        return LLMInvestigator(build_provider({"provider": "openai_compat", "model": model, "base_url": base_url}),
                               tools, actions)
    raise ValueError(f"unknown responder '{spec}'. Use: {RESPONDER_HELP}")


def assemble(
    *,
    tools: ToolRegistry,
    actions: ActionRegistry,
    runbooks: RunbookLibrary,
    investigator: InvestigatorStage,
    probe: Probe,
    policy: PolicyEngine,
    approvals: ApprovalChannel,
    state_dir: str | Path,
    identity: str = "tourniquet-agent",
    max_autonomy: Autonomy = Autonomy.AUTO,
    dry_run: bool = False,
    persist: bool = True,
    write_learn_files: bool = True,
    verifier_sleep: bool = True,
    listeners: list[Listener] | None = None,
) -> Tourniquet:
    state_dir = Path(state_dir)
    if "search_runbooks" not in tools.names():
        tools.register(SearchRunbooksTool(runbooks))
    audit = AuditLog(state_dir / "audit.jsonl")
    trust = TrustStore(state_dir / "trust.json")
    return Tourniquet(
        investigator=investigator,
        proposer=RunbookProposer(actions, runbooks),
        authorizer=Authorizer(policy, actions, trust, approvals, identity),
        executor=ActionExecutor(actions, audit, identity, dry_run=dry_run),
        verifier=Verifier(probe, sleep=verifier_sleep),
        learner=Learner(state_dir, trust, write_files=write_learn_files),
        runbooks=runbooks,
        audit=audit,
        state=FileStateStore(state_dir / "incidents") if persist else MemoryStateStore(),
        options=LoopOptions(dry_run=dry_run, max_autonomy=max_autonomy, identity=identity),
        listeners=listeners,
    )


def default_runbooks() -> RunbookLibrary:
    return RunbookLibrary.from_dir(bundled_dir("runbooks"))


def default_policy() -> BuiltinPolicyEngine:
    return BuiltinPolicyEngine.from_file(bundled_dir("policies") / "default.yaml")


def build_sim_engine(scenario, responder: str, state_dir: str | Path, approvals: ApprovalChannel | None = None,  # type: ignore[no-untyped-def]
                     listeners: list[Listener] | None = None, persist: bool = True, write_learn_files: bool = True):
    """Build a loop wired to a fresh simulated world for ``scenario``. Returns (engine, world)."""
    from tourniquet.sim.actions import SimProbe, sim_actions
    from tourniquet.sim.tools import sim_tools

    world = scenario.build_world()
    runbooks = default_runbooks()
    tools = ToolRegistry(sim_tools(world))
    tools.register(SearchRunbooksTool(runbooks))
    actions = ActionRegistry(sim_actions(world))
    engine = assemble(
        tools=tools, actions=actions, runbooks=runbooks,
        investigator=make_investigator(responder, tools, actions, runbooks),
        probe=SimProbe(world), policy=default_policy(),
        approvals=approvals or AutoApprove("simulated-operator"),
        state_dir=state_dir, persist=persist, write_learn_files=write_learn_files,
        verifier_sleep=False, listeners=listeners,
    )
    return engine, world


def build_from_config(cfg: TourniquetConfig, investigator_spec: str | None = None, dry_run: bool = False,
                      listeners: list[Listener] | None = None) -> Tourniquet:
    """Build a loop for real infrastructure from `tourniquet.yaml`."""
    from tourniquet.integrations import build_action_packs, build_probe, build_toolsets

    runbooks = RunbookLibrary.from_dir(cfg.runbooks_dir)
    tools = ToolRegistry(build_toolsets(cfg))
    tools.load_entry_points()
    actions = ActionRegistry(build_action_packs(cfg))
    actions.load_entry_points()

    if investigator_spec:
        investigator = make_investigator(investigator_spec, tools, actions, runbooks)
    else:
        investigator = LLMInvestigator(build_provider(cfg.llm.provider_kwargs()), tools, actions)

    policy: PolicyEngine
    if cfg.policy.engine == "opa":
        policy = OPAPolicyEngine(cfg.policy.opa_url or "http://localhost:8181",
                                 max_autonomy=Autonomy(cfg.max_autonomy))
    else:
        policy = BuiltinPolicyEngine.from_file(cfg.policy.path)

    approvals: ApprovalChannel
    inbox = FileInbox(Path(cfg.state_dir) / "approvals")
    match cfg.approvals.channel:
        case "cli":
            approvals = CLIApproval()
        case "inbox":
            approvals = InboxApproval(inbox, cfg.approvals.timeout_s)
        case "slack":
            from tourniquet.integrations.slack import SlackNotifier

            approvals = InboxApproval(inbox, cfg.approvals.timeout_s,
                                      notifier=SlackNotifier(cfg.approvals.slack_channel or "#incidents"))
        case "auto-approve":
            approvals = AutoApprove()
        case _:
            approvals = AutoDeny()

    return assemble(
        tools=tools, actions=actions, runbooks=runbooks, investigator=investigator,
        probe=build_probe(cfg), policy=policy, approvals=approvals, state_dir=cfg.state_dir,
        identity=cfg.identity, max_autonomy=Autonomy(cfg.max_autonomy), dry_run=dry_run, listeners=listeners,
    )
