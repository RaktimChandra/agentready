"""The gate registry, in the order the architecture's gate table lists them."""

from agentready.gates.apply import ApplyGate
from agentready.gates.base import Gate

GATES: tuple[Gate, ...] = (ApplyGate(),)

__all__ = ["GATES", "Gate"]
