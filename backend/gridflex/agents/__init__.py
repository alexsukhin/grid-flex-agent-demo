"""Three software agents. Each takes plain inputs, returns a result and writes to the log.

Prediction forecasts, optimisation chooses devices, dispatch exchanges messages. They are
ordinary programs: none of them is a language model.
"""

from .dispatch import DispatchAgent
from .optimisation import OptimisationAgent
from .prediction import PredictionAgent

__all__ = ["DispatchAgent", "OptimisationAgent", "PredictionAgent"]
