"""The gate registry, in the order the architecture's gate table lists them."""

from agentready.gates.api import ApiGate
from agentready.gates.apply import ApplyGate
from agentready.gates.base import Gate
from agentready.gates.churn import ChurnGate
from agentready.gates.complexity import ComplexityGate
from agentready.gates.debug import DebugGate
from agentready.gates.lint import LintGate
from agentready.gates.scope import ScopeGate
from agentready.gates.scratch import ScratchGate
from agentready.gates.security import SecurityGate
from agentready.gates.style import StyleGate
from agentready.gates.syntax import SyntaxGate
from agentready.gates.tests import TestsGate

GATES: tuple[Gate, ...] = (
    ApplyGate(),
    SyntaxGate(),
    ScratchGate(),
    TestsGate(),
    DebugGate(),
    LintGate(),
    SecurityGate(),
    ComplexityGate(),
    ScopeGate(),
    ChurnGate(),
    StyleGate(),
    ApiGate(),
)

__all__ = ["GATES", "Gate"]
