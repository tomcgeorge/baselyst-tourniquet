"""Action contract.

An *action* is a typed, bounded, ideally reversible change: ``rollback_release``,
``scale_deployment``, ``toggle_feature_flag``... The LLM never writes shell commands.
It picks an action name and fills parameters that are validated against a pydantic
model before the policy engine even sees them.

Implementations must be **idempotent** with respect to ``proposal_id`` and should return
a ``rollback_token`` that ``rollback()`` can use to undo the change.
"""

from __future__ import annotations

import importlib.metadata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError

from tourniquet.core.models import ActionProposal, ActionResult


@dataclass
class ActionContext:
    environment: str = "production"
    dry_run: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


class Action(ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    params_model: ClassVar[type[BaseModel]]
    reversible: ClassVar[bool] = True

    def validate(self, params: dict[str, Any]) -> BaseModel:
        return self.params_model.model_validate(params)

    def target_service(self, params: BaseModel) -> str:
        return str(getattr(params, "service", "unknown"))

    def blast_radius(self, params: BaseModel, ctx: ActionContext) -> int:
        """How many units (services, pods, hosts) this change can affect. Override per action."""
        return 1

    @abstractmethod
    def execute(self, proposal: ActionProposal, params: BaseModel, ctx: ActionContext) -> ActionResult: ...

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        """Undo a previous execution using ``result.rollback_token``. Return None if not possible."""
        return None

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "reversible": self.reversible,
            "params_schema": self.params_model.model_json_schema(),
        }


class ActionRegistry:
    def __init__(self, actions: list[Action] | None = None) -> None:
        self._actions: dict[str, Action] = {}
        for a in actions or []:
            self.register(a)

    def register(self, action: Action) -> None:
        self._actions[action.name] = action

    def get(self, name: str) -> Action | None:
        return self._actions.get(name)

    def names(self) -> list[str]:
        return list(self._actions)

    def catalog(self) -> list[dict[str, Any]]:
        return [a.describe() for a in self._actions.values()]

    def check(self, proposal: ActionProposal) -> tuple[Action | None, BaseModel | None, str | None]:
        """Resolve and validate a proposal. Returns (action, params, error)."""
        action = self._actions.get(proposal.action)
        if action is None:
            return None, None, f"unknown action '{proposal.action}' (catalog: {', '.join(self.names())})"
        try:
            return action, action.validate(proposal.params), None
        except ValidationError as exc:
            return action, None, f"invalid params for {proposal.action}: {exc.errors(include_url=False)}"

    def load_entry_points(self, group: str = "tourniquet.actions") -> None:
        for ep in importlib.metadata.entry_points(group=group):
            obj = ep.load()
            self.register(obj() if isinstance(obj, type) else obj)
