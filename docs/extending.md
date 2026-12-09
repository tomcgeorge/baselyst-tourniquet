# Extending Tourniquet

Full runnable examples are in [`examples/`](../examples).

## A read-only tool

```python
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema

class QueryDatadog(Tool):
    name = "query_datadog"
    description = "Run a Datadog metrics query for a service over the last N minutes."
    input_schema = schema({"query": {"type": "string"}, "minutes": {"type": "integer"}})

    def run(self, args: dict, ctx: ToolContext) -> ToolOutput:
        series = my_client.query(args["query"], args["minutes"])
        return ToolOutput(summary=f"{len(series)} points", data=series)
```

## A typed action

```python
from pydantic import BaseModel
from tourniquet.actions.base import Action, ActionContext
from tourniquet.core.models import ActionProposal, ActionResult

class DrainNodeParams(BaseModel, extra="forbid"):
    node: str

class DrainNode(Action):
    name = "drain_node"
    description = "Cordon and drain a single node."
    params_model = DrainNodeParams
    reversible = True

    def target_service(self, params: DrainNodeParams) -> str:
        return params.node

    def blast_radius(self, params: DrainNodeParams, ctx: ActionContext) -> int:
        return 1

    def execute(self, proposal: ActionProposal, params: DrainNodeParams, ctx: ActionContext) -> ActionResult:
        my_cluster.cordon_and_drain(params.node)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"drained {params.node}", rollback_token={"node": params.node})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        my_cluster.uncordon(result.rollback_token["node"])
        return None
```

Then allow it in policy:

```yaml
rules:
  - match: {action: drain_node, environment: production}
    decision: require_approval
```

## Registering through entry points

```toml
# your package's pyproject.toml
[project.entry-points."tourniquet.tools"]
query_datadog = "my_pkg.tools:QueryDatadog"

[project.entry-points."tourniquet.actions"]
drain_node = "my_pkg.actions:DrainNode"
```

## Replacing a stage

Any object satisfying the matching `Protocol` in `tourniquet.stages.base` works. Pass it to `Tourniquet(...)` or swap the attribute on an assembled engine (`engine.verifier = MyVerifier()`).

## Adding a scenario

Copy a file in `bench/scenarios/`, change `faults`, `alert` and `ground_truth`, set `split`, then run `tourniquet bench --ids your-id`.
