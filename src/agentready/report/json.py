"""JSON report: the `Report` model itself, with a stable `schema_version`."""

from agentready.models import Report


def render_json(report: Report) -> str:
    return report.model_dump_json(indent=2) + "\n"
