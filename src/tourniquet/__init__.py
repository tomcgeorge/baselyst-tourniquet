"""Baselyst Tourniquet: a closed-loop AI SRE framework.

Don't trust the agent, verify the system.

The loop:  investigate → propose → authorize → act → verify → learn
"""

__version__ = "0.1.0"

from tourniquet.core.models import (  # noqa: E402
    ActionProposal,
    Alert,
    Diagnosis,
    Evidence,
    Incident,
    Stage,
)

__all__ = [
    "__version__",
    "ActionProposal",
    "Alert",
    "Diagnosis",
    "Evidence",
    "Incident",
    "Stage",
]
