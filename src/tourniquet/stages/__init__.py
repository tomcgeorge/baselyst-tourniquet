"""The six stages of the loop. Each is a small, swappable component behind a Protocol."""

from tourniquet.stages.act import ActionExecutor
from tourniquet.stages.authorize import Authorizer
from tourniquet.stages.base import Investigation
from tourniquet.stages.baselines import NoOpInvestigator, RunbookBaselineInvestigator
from tourniquet.stages.investigate import LLMInvestigator
from tourniquet.stages.learn import Learner
from tourniquet.stages.propose import RunbookProposer
from tourniquet.stages.verify import Verifier

__all__ = [
    "ActionExecutor",
    "Authorizer",
    "Investigation",
    "LLMInvestigator",
    "Learner",
    "NoOpInvestigator",
    "RunbookBaselineInvestigator",
    "RunbookProposer",
    "Verifier",
]
