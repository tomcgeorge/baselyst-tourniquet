"""A deterministic simulated microservice system for demos, tests and the bench.

It is small on purpose: seven services, realistic fault signatures in logs/metrics/deploys,
and actions that really change state, so a wrong fix *stays broken* and the verifier
catches it. The same scenarios are meant to be replayed against a real Kubernetes
sandbox via Chaos Mesh (see deploy/sandbox), where the bench scores the same metrics.
"""

from tourniquet.sim.scenarios import Scenario, load_scenarios
from tourniquet.sim.world import Fault, SimWorld

__all__ = ["Fault", "Scenario", "SimWorld", "load_scenarios"]
