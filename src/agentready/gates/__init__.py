"""The gate registry, in the order the architecture's gate table lists them."""

from agentready.gates.apply import ApplyGate
from agentready.gates.base import Gate
from agentready.gates.scratch import ScratchGate
from agentready.gates.syntax import SyntaxGate

GATES: tuple[Gate, ...] = (ApplyGate(), SyntaxGate(), ScratchGate())

__all__ = ["GATES", "Gate"]
