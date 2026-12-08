"""Report renderers: JSON for machines, Markdown for pull-request comments, SARIF for scanners."""

from collections.abc import Callable
from typing import Literal

from agentready.models import Report
from agentready.report.json import render_json
from agentready.report.markdown import render_markdown
from agentready.report.sarif import render_sarif

Format = Literal["json", "markdown", "sarif"]

RENDERERS: dict[Format, Callable[[Report], str]] = {
    "json": render_json,
    "markdown": render_markdown,
    "sarif": render_sarif,
}

__all__ = ["RENDERERS", "Format", "render_json", "render_markdown", "render_sarif"]
