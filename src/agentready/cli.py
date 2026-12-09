"""The `agentready` command line.

Exit codes are part of the interface (CI branches on them): 0 ready, 1 review (only with
`--fail-on review`), 2 block, 3 usage or internal error. Click reports usage errors with code 2,
which would read as "block", so the command group remaps them to 3.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text
from typer.core import TyperGroup

from agentready.engine import check as check_patch
from agentready.gates import GATES
from agentready.models import Policy, Report
from agentready.providers import (
    BlobProvider,
    DirectoryProvider,
    GitTreeProvider,
    PreImageProvider,
    ProviderError,
)
from agentready.report import render_json, render_markdown, render_sarif

EXIT_READY, EXIT_REVIEW, EXIT_BLOCK, EXIT_ERROR = 0, 1, 2, 3
# Typer >= 0.20 vendors Click; older versions use Click itself. Both raise subclasses of
# BadParameter's ClickException base, so it is found through the MRO rather than imported.
_CLICK_ERROR: type[Exception] = next(
    c for c in typer.BadParameter.__mro__ if c.__name__ == "ClickException"
)
_STYLES = {"pass": "green", "warn": "yellow", "fail": "bold red", "skip": "dim"}
_VERDICT_STYLES = {"ready": "bold green", "review": "bold yellow", "block": "bold red"}


class _Group(TyperGroup):
    def main(
        self,
        args: Sequence[str] | None = None,
        prog_name: str | None = None,
        complete_var: str | None = None,
        standalone_mode: bool = True,
        windows_expand_args: bool = True,
        **extra: Any,
    ) -> Any:
        try:
            code = super().main(args, prog_name, complete_var, False, windows_expand_args, **extra)
        except _CLICK_ERROR as exc:
            getattr(exc, "show")()  # noqa: B009 - the base class is only known at runtime
            sys.exit(EXIT_ERROR)
        except typer.Abort:
            sys.exit(EXIT_ERROR)
        if not standalone_mode:
            return code
        sys.exit(code if isinstance(code, int) else EXIT_READY)


class OutputFormat(StrEnum):
    text = "text"
    json = "json"
    markdown = "markdown"
    sarif = "sarif"


class FailOn(StrEnum):
    block = "block"
    review = "review"


_RENDERERS = {
    OutputFormat.json: render_json,
    OutputFormat.markdown: render_markdown,
    OutputFormat.sarif: render_sarif,
}


app = typer.Typer(
    cls=_Group,
    help="Merge-readiness gates for code written by AI agents.",
    no_args_is_help=True,
    add_completion=False,
)


def _study_app() -> typer.Typer:
    """The study's sub-app when the `study` extra (pandas, scipy …) is installed."""
    try:
        from agentready.study.cli import app as real  # noqa: PLC0415 - optional extra
    except ImportError:
        fallback = typer.Typer(help="Reproduce the study (needs the `study` extra).")

        @fallback.callback(invoke_without_command=True)
        def study() -> None:
            """The study commands ship with the `study` extra: pip install 'agentready[study]'."""
            typer.echo(
                "The study commands need the study extra: pip install 'agentready[study]'",
                err=True,
            )
            raise typer.Exit(EXIT_ERROR)

        return fallback
    return real


app.add_typer(_study_app(), name="study")


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(EXIT_ERROR)


def _read_patch(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    if not path.is_file():
        raise _fail(f"patch file not found: {source}")
    return path.read_text(encoding="utf-8", errors="surrogateescape")


def _provider(repo: Path, base: str | None) -> PreImageProvider:
    """A working tree by default; with --base, exact index blobs backed by that revision."""
    if base is None:
        return DirectoryProvider(repo)
    return BlobProvider(repo, GitTreeProvider(repo, base))


@app.command()
def check(
    patch: Annotated[str, typer.Argument(help="Unified diff to check, or - for stdin.")],
    *,
    repo: Annotated[Path, typer.Option(help="Repository the patch applies to.")] = Path("."),
    base: Annotated[
        str | None, typer.Option(help="Read pre-images from this git revision of --repo.")
    ] = None,
    reference: Annotated[
        Path | None, typer.Option(help="A trusted patch for the same task to compare against.")
    ] = None,
    policy: Annotated[str, typer.Option(help="Bundled policy name or TOML file.")] = "default",
    output_format: Annotated[OutputFormat, typer.Option("--format")] = OutputFormat.text,
    output: Annotated[Path | None, typer.Option(help="Write the report here.")] = None,
    fail_on: Annotated[FailOn, typer.Option(help="Lowest verdict that fails.")] = FailOn.block,
) -> None:
    """Check a patch and report whether it is ready to merge."""
    text = _read_patch(patch)
    reference_text = _read_patch(str(reference)) if reference else None
    try:
        rules = Policy.load(policy)
    except (ValueError, OSError) as exc:
        raise _fail(f"cannot load policy {policy!r}: {exc}") from exc
    try:
        with _provider(repo, base) as provider:
            report = check_patch(text, provider, reference_text, rules)
    except ProviderError as exc:
        raise _fail(str(exc)) from exc
    _emit(report, output_format, output)
    if report.verdict == "block":
        raise typer.Exit(EXIT_BLOCK)
    if report.verdict == "review" and fail_on is FailOn.review:
        raise typer.Exit(EXIT_REVIEW)


@app.command()
def gates() -> None:
    """List the gates with what each checks."""
    table = Table("Gate", "Kind", "Check", "Fails or warns when", box=None)
    for gate in GATES:
        table.add_row(gate.id, gate.kind, gate.title, gate.description)
    Console().print(table)


def _emit(report: Report, output_format: OutputFormat, output: Path | None) -> None:
    if output_format is OutputFormat.text:
        if output is None:
            _print_text(report, Console())
        else:
            with output.open("w", encoding="utf-8") as handle:
                _print_text(report, Console(file=handle, width=120, no_color=True))
        return
    rendered = _RENDERERS[output_format](report)
    if output is None:
        sys.stdout.write(rendered)
    else:
        output.write_text(rendered, encoding="utf-8")


def _print_text(report: Report, console: Console) -> None:
    verdict = Text(report.verdict.upper(), style=_VERDICT_STYLES[report.verdict])
    console.print(Text.assemble("AgentReady: ", verdict, f"  score {report.score:.0f}/100"))
    table = Table("Gate", "Check", "Result", "Findings", box=None, pad_edge=False)
    titles = {gate.id: gate.title for gate in GATES}
    for result in report.gates:
        count = sum(f.severity != "info" for f in result.findings)
        status = Text(result.status, style=_STYLES[result.status])
        table.add_row(result.gate, titles.get(result.gate, ""), status, str(count or ""))
    console.print(table)
    for result in report.gates:
        for finding in result.findings:
            if finding.severity == "info":
                continue
            where = f"{finding.path}:{finding.line}" if finding.line else finding.path or ""
            line = f"  {finding.severity:5} {finding.gate:13} {where} {finding.message}"
            console.print(line, markup=False, highlight=False)
