"""Report renderers: JSON for machines, Markdown for pull-request comments."""

from collections.abc import Callable
from typing import Literal

from agentready.models import Report
from agentready.report.json import render_json
from agentready.report.markdown import render_markdown

Format = Literal["json", "markdown"]

RENDERERS: dict[Format, Callable[[Report], str]] = {
    "json": render_json,
    "markdown": render_markdown,
}

__all__ = ["RENDERERS", "Format", "render_json", "render_markdown"]
