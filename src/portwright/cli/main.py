"""Main CLI entry point for portwright.

Deterministic converter, per file or per folder, with machine-parseable stdout.
"""

import shutil
from pathlib import Path
from typing import NoReturn

import typer
from rich.console import Console

from ..pipeline import ConversionPipeline
from ..reporting import append_file_result
from ..rf_engine.dependency_analyzer import DependencyAnalyzer

app = typer.Typer(add_completion=False)
console = Console(stderr=True)


#: Files the engines convert; in a folder, everything else is copied unchanged
SUPPORTED_SUFFIXES = (".py", ".robot", ".resource")

#: Folders a suite never needs in its converted copy
SKIPPED_DIRS = frozenset({"__pycache__", "node_modules", "venv"})


def _print_error(
    input_path: Path, error_detail: str, stderr_message: str | None = None
) -> None:
    """The machine-parseable error contract on stdout, a readable line on stderr."""
    print("status: error")
    print(f"input: {input_path}")
    print(f"error: {error_detail}")
    console.print(f"❌ {stderr_message or error_detail}", style="red")


def _emit_error(
    input_path: Path, error_detail: str, stderr_message: str | None = None
) -> NoReturn:
    """Emit the machine-parseable error contract to stdout, a human-readable
    message to stderr, then exit non-zero.

    Every failure path — pre-flight validation and mid-conversion
    exceptions alike — must produce the same `status: error` / `input:` /
    `error:` stdout shape, so an agent parsing stdout never sees empty
    output on failure.
    """
    _print_error(input_path, error_detail, stderr_message)
    raise typer.Exit(1)


def _convert_file(
    pipeline: ConversionPipeline,
    input_path: Path,
    output_path: Path,
    report: Path,
    verbose: bool,
) -> tuple[int, int]:
    """Convert one file, write it, report it and print its stdout block.

    Raises on a conversion failure, before anything is written or printed.
    Returns (conversions, unconverted).
    """
    original = input_path.read_text(encoding="utf-8")
    result = pipeline.convert(original, file_path=input_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.code, encoding="utf-8")
    append_file_result(
        report,
        input_path,
        result.ast_stats,
        result.unconverted_patterns,
        result.conversions,
    )

    # Machine-parseable stdout
    print("status: success")
    print(f"input: {input_path}")
    print(f"output: {output_path}")
    print(f"conversions: {result.conversions}")
    print(f"unconverted: {len(result.unconverted_patterns)}")
    for pattern in result.unconverted_patterns:
        print(f"pattern: {pattern.pattern_type}")
        if pattern.line_numbers:
            for line in pattern.line_numbers:
                print(f"line: {line}")
        print(f"snippet: {pattern.code_snippet.strip()}")
        if pattern.suggested_fix:
            print(f"fix: {pattern.suggested_fix}")
        if pattern.docs_url:
            print(f"docs: {pattern.docs_url}")

    # Human-readable stderr via rich (goes to stderr, not stdout)
    console.print(f"✅ Converted {input_path} → {output_path}", style="green")
    if verbose and result.ast_stats:
        for key, count in result.ast_stats.items():
            if count > 0:
                console.print(f"   {key}: {count}", style="dim")
    if result.unconverted_patterns:
        console.print(
            f"⚠️  {len(result.unconverted_patterns)} pattern(s) need manual review",
            style="yellow",
        )
    return result.conversions, len(result.unconverted_patterns)


def _suite_files(root: Path) -> list[Path]:
    """Every file of a suite, in a stable order, without hidden or tool folders."""
    found: list[Path] = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if any(p.startswith(".") or p in SKIPPED_DIRS for p in parts):
            continue
        if path.is_file():
            found.append(path)
    return found


def _convert_folder(
    pipeline: ConversionPipeline,
    input_dir: Path,
    output_dir: Path,
    report: Path,
    verbose: bool,
) -> None:
    """Mirror a folder: convert the supported files, copy the rest, then summarize."""
    converted = failed = copied = conversions = unconverted = 0
    for source in _suite_files(input_dir):
        target = output_dir / source.relative_to(input_dir)
        if source.suffix not in SUPPORTED_SUFFIXES:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied += 1
            continue
        try:
            done, left = _convert_file(pipeline, source, target, report, verbose)
        except Exception as e:  # noqa: BLE001 - reported per file, the folder goes on
            _print_error(
                source, str(e), stderr_message=f"Failed to convert {source}: {e}"
            )
            failed += 1
            continue
        converted += 1
        conversions += done
        unconverted += left

    print("summary: folder")
    print(f"input: {input_dir}")
    print(f"output: {output_dir}")
    print(f"files: {converted + failed}")
    print(f"failed: {failed}")
    print(f"copied: {copied}")
    print(f"conversions: {conversions}")
    print(f"unconverted: {unconverted}")
    console.print(
        f"📁 {converted} file(s) converted, {failed} failed, {copied} copied "
        f"→ {output_dir} ({unconverted} pattern(s) need manual review; report: {report})",
        style="red" if failed else "green",
    )
    if failed:
        raise typer.Exit(1)


@app.command()
def convert(
    input_path: Path = typer.Argument(
        ...,
        help="Selenium file (.py, .robot, .resource) or a folder of them to convert",
    ),
    output_path: Path | None = typer.Argument(
        None,
        help=(
            "Output file or folder. Default: {stem}_playwright{ext} for a file, "
            "{folder}_playwright for a folder"
        ),
    ),
    report: Path | None = typer.Option(
        None,
        "--report",
        help=(
            "Path to the append-only migration report. Default: migration_report.md "
            "in the current folder for a file, in the output folder for a folder"
        ),
    ),
    default_prefix: str | None = typer.Option(
        None,
        "--default-prefix",
        help=(
            "Strategy for unprefixed Robot Framework locators (id, xpath, etc.). "
            "Default: match as SeleniumLibrary does, by id or name"
        ),
    ),
    project_root: Path | None = typer.Option(
        None,
        "--project-root",
        help=(
            "RF only: the suite's folder. A locator defined in one file and used "
            "as a locator in another is then rewritten instead of left open. "
            "Default: the input folder, when converting a folder"
        ),
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Show detailed conversion statistics"
    ),
) -> None:
    """
    Convert a Selenium file, or a whole folder, to Playwright.

    A file is written to the output path; a folder is mirrored into the output
    folder, with supported files converted and everything else copied. Each
    converted file appends a section to the migration report. Outputs
    machine-parseable key:value lines to stdout for agent consumption.
    """
    if not input_path.exists():
        _emit_error(input_path, f"File not found: {input_path}")

    folder = input_path.is_dir()
    if not folder and input_path.suffix not in SUPPORTED_SUFFIXES:
        _emit_error(
            input_path,
            f"Unsupported file type: {input_path.suffix} "
            f"(supported: {', '.join(SUPPORTED_SUFFIXES)})",
        )

    if output_path is None:
        output_path = (
            input_path.with_name(f"{input_path.name}_playwright")
            if folder
            else input_path.with_stem(f"{input_path.stem}_playwright")
        )
    if folder:
        source, target = input_path.resolve(), output_path.resolve()
        if target == source or source in target.parents:
            _emit_error(
                input_path, f"Output folder must be outside the input: {output_path}"
            )
        if output_path.is_file():
            _emit_error(input_path, f"Output is a file, not a folder: {output_path}")
    if report is None:
        report = (
            output_path / "migration_report.md"
            if folder
            else Path("migration_report.md")
        )

    if default_prefix:
        # stderr: stdout is the agent contract
        typer.echo(
            f"warning: --default-prefix {default_prefix} replaces SeleniumLibrary's own "
            "match (id or name) for locators without a strategy; the converted "
            "tests may look for different elements. SeleniumLibrary has no "
            "setting that changes its match, so leave the flag out.",
            err=True,
        )
    root = project_root if project_root is not None or not folder else input_path
    if root is not None and not root.is_dir():
        _emit_error(input_path, f"Project root is not a folder: {root}")

    try:
        pipeline = ConversionPipeline(default_prefix=default_prefix, project_root=root)
    except Exception as e:
        _emit_error(input_path, str(e), stderr_message=f"Failed to analyse {root}: {e}")

    if folder:
        output_path.mkdir(parents=True, exist_ok=True)
        _convert_folder(pipeline, input_path, output_path, report, verbose)
        return

    try:
        _convert_file(pipeline, input_path, output_path, report, verbose)
    except Exception as e:
        _emit_error(
            input_path, str(e), stderr_message=f"Failed to convert {input_path}: {e}"
        )


@app.command()
def version() -> None:
    """Show version information."""
    from portwright import __version__

    print(f"portwright {__version__}")


@app.command("analyze-deps", hidden=True)
def analyze_deps(
    input_path: Path = typer.Argument(
        ..., help="Robot Framework file to analyze (.robot, .resource)"
    ),
    output_format: str = typer.Option(
        "plain",
        "--format",
        help="Output format: plain (machine-parseable) or json",
    ),
) -> None:
    """
    Analyze dependencies of a Robot Framework file.

    Outputs machine-parseable key:value lines to stdout.
    Human-readable summary goes to stderr.
    """
    if not input_path.exists():
        console.print(f"❌ File not found: {input_path}", style="red")
        raise typer.Exit(1)

    if not input_path.is_file():
        console.print(f"❌ Expected a file, got a directory: {input_path}", style="red")
        raise typer.Exit(1)

    supported = {".robot", ".resource"}
    if input_path.suffix not in supported:
        console.print(f"❌ Unsupported file type: {input_path.suffix}", style="red")
        console.print(f"   Supported: {', '.join(supported)}", style="dim")
        raise typer.Exit(1)

    graph = DependencyAnalyzer.analyze(input_path)

    if output_format.lower() == "json":
        import json

        data = {
            "root": str(graph.root),
            "resources": [str(p) for p in graph.resources],
            "variables": [str(p) for p in graph.variables],
            "local_libraries": [str(p) for p in graph.local_libraries],
            "external_libraries": graph.external_libraries,
            "errors": graph.errors,
        }
        print(json.dumps(data, indent=2))
    else:
        # Machine-parseable stdout
        print(f"root: {graph.root}")
        print(f"resources: {len(graph.resources)}")
        for path in graph.resources:
            print(f"resource: {path}")
        print(f"variables: {len(graph.variables)}")
        for path in graph.variables:
            print(f"variable: {path}")
        print(f"local_libraries: {len(graph.local_libraries)}")
        for path in graph.local_libraries:
            print(f"local_library: {path}")
        print(f"external_libraries: {len(graph.external_libraries)}")
        for name in graph.external_libraries:
            print(f"external_library: {name}")
        print(f"errors: {len(graph.errors)}")
        for error in graph.errors:
            print(f"error: {error}")

    # Human-readable stderr via rich
    console.print(
        f"📊 Analyzed {input_path} — {len(graph.resources)} resource(s), "
        f"{len(graph.variables)} variable file(s), "
        f"{len(graph.local_libraries)} local library/ies, "
        f"{len(graph.external_libraries)} external library/ies",
        style="green",
    )
    if graph.errors:
        console.print(
            f"⚠️  {len(graph.errors)} error(s) during analysis",
            style="yellow",
        )
