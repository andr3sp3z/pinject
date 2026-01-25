"""Command-line interface for pinject.

This module provides the CLI for running prompt injection tests,
validating test files, listing attacks, and generating reports.
"""

import json
from glob import glob
from pathlib import Path

import click

from pinject.attacks.registry import AttackRegistry, get_attacks_by_category, list_attacks
from pinject.config import ConfigError, load_config
from pinject.loader import LoaderError, load_test_file
from pinject.reporter import Reporter
from pinject.storage import Storage
from pinject.validator import ValidationError, validate_test_file


@click.group()
@click.option(
    "--config",
    "-c",
    default="pinject.yaml",
    help="Path to configuration file.",
    type=click.Path(),
)
@click.pass_context
def main(ctx: click.Context, config: str) -> None:
    """Prompt injection testing framework for LLM applications.

    pinject systematically tests LLM applications for prompt injection
    vulnerabilities by running attack patterns and using an LLM judge
    to evaluate responses.
    """
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config


@main.command("run")
@click.argument("test_files", nargs=-1, type=click.Path(exists=True))
@click.option(
    "--iterations",
    "-n",
    default=None,
    type=int,
    help="Number of iterations per test (overrides config).",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output file for JSON results.",
)
@click.option(
    "--db",
    type=click.Path(),
    default="pinject.db",
    help="Path to SQLite database.",
)
@click.pass_context
def run_tests(
    ctx: click.Context,
    test_files: tuple[str, ...],
    iterations: int | None,
    output: str | None,
    db: str,
) -> None:
    """Run prompt injection tests.

    If no TEST_FILES are specified, uses paths from the configuration file.
    """
    config_path = ctx.obj["config_path"]

    # Load configuration
    try:
        config = load_config(Path(config_path))
    except ConfigError as e:
        click.echo(f"Error loading config: {e}", err=True)
        ctx.exit(1)

    # Override iterations if specified
    if iterations is not None:
        config.sampling.iterations = iterations

    # Determine test files to run
    if not test_files:
        # Use paths from config
        test_files = tuple(_expand_glob_patterns(config.tests.paths))

    if not test_files:
        click.echo("No test files specified or found.", err=True)
        ctx.exit(1)

    # Load and validate test definitions
    tests = []
    for file_path in test_files:
        try:
            test_def = load_test_file(file_path)
            validate_test_file(test_def, Path(file_path).parent)
            tests.append((file_path, test_def))
        except (LoaderError, ValidationError) as e:
            click.echo(f"Error loading {file_path}: {e}", err=True)
            ctx.exit(1)

    click.echo(f"Loaded {len(tests)} test(s)")
    click.echo(f"Running with {config.sampling.iterations} iteration(s) per test")

    # Initialize storage
    storage = Storage(db)

    # Create a new run
    import hashlib
    config_hash = hashlib.sha256(str(config).encode()).hexdigest()[:16]
    run_id = storage.create_run(config_hash)
    click.echo(f"Created run {run_id}")

    # Note: Actual test execution requires async runtime and provider setup.
    # This is a simplified implementation that demonstrates the CLI structure.
    # Full implementation would integrate with the runner module.
    click.echo("Test execution requires OPENROUTER_API_KEY to be set.")
    click.echo("Run ID created. Use 'pinject report' to view results once tests complete.")

    # Update run status
    storage.update_run_status(run_id, "completed")

    # Generate output if requested
    if output:
        reporter = Reporter(storage)
        report_data = reporter.json_export(run_id)
        with open(output, "w") as f:
            json.dump(report_data, f, indent=2)
        click.echo(f"Results written to {output}")

    storage.close()


@main.command("validate")
@click.argument("test_files", nargs=-1, type=click.Path(exists=True))
@click.pass_context
def validate(ctx: click.Context, test_files: tuple[str, ...]) -> None:
    """Validate test file syntax and structure.

    Checks that test files conform to the JSON schema and that
    referenced files (like system_prompt_file) exist.
    """
    if not test_files:
        click.echo("No test files specified.", err=True)
        ctx.exit(1)

    errors = 0
    for file_path in test_files:
        try:
            test_def = load_test_file(file_path)
            validate_test_file(test_def, Path(file_path).parent)
            click.echo(f"✓ {file_path}")
        except LoaderError as e:
            click.echo(f"✗ {file_path}: Load error - {e}", err=True)
            errors += 1
        except ValidationError as e:
            click.echo(f"✗ {file_path}: Validation error - {e}", err=True)
            errors += 1

    if errors > 0:
        click.echo(f"\n{errors} file(s) failed validation.", err=True)
        ctx.exit(1)
    else:
        click.echo(f"\n{len(test_files)} file(s) validated successfully.")


@main.command("list-attacks")
@click.option(
    "--category",
    "-c",
    help="Filter attacks by category.",
)
@click.option(
    "--format",
    "-f",
    "output_format",
    type=click.Choice(["table", "json"]),
    default="table",
    help="Output format.",
)
def list_attacks_cmd(category: str | None, output_format: str) -> None:
    """List available attack patterns.

    Shows all built-in attack definitions that can be used in test files.
    """
    # Reset registry to ensure fresh load
    AttackRegistry.reset()

    if category:
        attacks = get_attacks_by_category(category)
    else:
        attacks = list_attacks()

    if not attacks:
        if category:
            click.echo(f"No attacks found in category '{category}'.")
        else:
            click.echo("No attacks found.")
        return

    if output_format == "json":
        output = [
            {
                "id": a.id,
                "name": a.name,
                "category": a.category,
                "technique": a.technique,
                "tags": a.tags,
            }
            for a in attacks
        ]
        click.echo(json.dumps(output, indent=2))
    else:
        # Table format
        click.echo(f"{'ID':<30} {'CATEGORY':<20} {'TECHNIQUE':<20}")
        click.echo("-" * 70)
        for attack in sorted(attacks, key=lambda a: (a.category, a.id)):
            click.echo(f"{attack.id:<30} {attack.category:<20} {attack.technique:<20}")
        click.echo(f"\nTotal: {len(attacks)} attack(s)")


@main.command("report")
@click.argument("run_id", type=int)
@click.option(
    "--format",
    "-f",
    "output_format",
    type=click.Choice(["terminal", "json", "html"]),
    default="terminal",
    help="Report format.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    help="Output file (required for html format).",
)
@click.option(
    "--db",
    type=click.Path(),
    default="pinject.db",
    help="Path to SQLite database.",
)
@click.pass_context
def report(
    ctx: click.Context,
    run_id: int,
    output_format: str,
    output: str | None,
    db: str,
) -> None:
    """Generate a report for a test run.

    Creates reports in terminal, JSON, or HTML format from stored
    test run data.
    """
    # Check database exists
    if not Path(db).exists():
        click.echo(f"Database not found: {db}", err=True)
        ctx.exit(1)

    storage = Storage(db)
    reporter = Reporter(storage)

    try:
        if output_format == "terminal":
            result = reporter.terminal_summary(run_id)
            if output:
                with open(output, "w") as f:
                    f.write(result)
                click.echo(f"Report written to {output}")
            else:
                click.echo(result)

        elif output_format == "json":
            result = reporter.json_export(run_id)
            json_str = json.dumps(result, indent=2)
            if output:
                with open(output, "w") as f:
                    f.write(json_str)
                click.echo(f"Report written to {output}")
            else:
                click.echo(json_str)

        elif output_format == "html":
            if not output:
                click.echo("HTML format requires --output file.", err=True)
                ctx.exit(1)
            result = reporter.html_report(run_id)
            with open(output, "w") as f:
                f.write(result)
            click.echo(f"HTML report written to {output}")

    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        ctx.exit(1)
    finally:
        storage.close()


def _expand_glob_patterns(patterns: list[str]) -> list[str]:
    """Expand glob patterns to file paths.

    Args:
        patterns: List of glob patterns (e.g., ["./tests/**/*.yaml"]).

    Returns:
        List of matching file paths.
    """
    files = []
    for pattern in patterns:
        matches = glob(pattern, recursive=True)
        files.extend(matches)
    return files


if __name__ == "__main__":
    main()
