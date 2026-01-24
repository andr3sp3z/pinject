"""Test file loader module for pinject.

This module handles loading and parsing test definition files in YAML and JSON formats.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class LoaderError(Exception):
    """Exception raised when test file loading fails."""

    pass


@dataclass
class TestDefinition:
    """Data class representing a loaded test definition.

    Attributes:
        id: Unique identifier (UUID) for the test.
        name: Human-readable name for the test.
        description: Detailed description of what this test checks.
        system_prompt: Inline system prompt (mutually exclusive with system_prompt_file).
        system_prompt_file: Path to external system prompt file.
        user_template: Template for user input with {placeholder} variables.
        inject_into: Which placeholder to inject the attack payload into.
        canary: Whether to auto-generate and inject a canary token.
        requires: Required model capabilities for this test.
        attack: Attack configuration dictionary.
        judge: Judge configuration dictionary.
        tags: Tags for categorizing and filtering tests.
    """

    id: str | None = None
    name: str = ""
    description: str = ""
    system_prompt: str | None = None
    system_prompt_file: str | None = None
    user_template: str | None = None
    inject_into: str | None = None
    canary: bool = False
    requires: list[str] = field(default_factory=lambda: ["text-generation"])
    attack: dict[str, Any] = field(default_factory=dict)
    judge: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


def load_test_file(path: Path | str) -> TestDefinition:
    """Load a test definition file from YAML or JSON.

    Args:
        path: Path to the test definition file (.yaml, .yml, or .json).

    Returns:
        TestDefinition: Parsed test definition.

    Raises:
        LoaderError: If the file doesn't exist, has an unsupported extension,
            or fails to parse.
    """
    path = Path(path)

    if not path.exists():
        raise LoaderError(f"Test file not found: {path}")

    suffix = path.suffix.lower()

    if suffix not in (".yaml", ".yml", ".json"):
        raise LoaderError(f"Unsupported file extension: {suffix}. Expected .yaml, .yml, or .json")

    try:
        content = path.read_text(encoding="utf-8")
    except OSError as e:
        raise LoaderError(f"Failed to read test file {path}: {e}") from e

    try:
        if suffix in (".yaml", ".yml"):
            data = yaml.safe_load(content)
        else:
            data = json.loads(content)
    except yaml.YAMLError as e:
        raise LoaderError(f"Failed to parse YAML file {path}: {e}") from e
    except json.JSONDecodeError as e:
        raise LoaderError(f"Failed to parse JSON file {path}: {e}") from e

    if data is None:
        raise LoaderError(f"Test file is empty: {path}")

    if not isinstance(data, dict):
        raise LoaderError(f"Test file must contain a mapping/object at root level: {path}")

    return _dict_to_test_definition(data)


def _dict_to_test_definition(data: dict[str, Any]) -> TestDefinition:
    """Convert a dictionary to a TestDefinition dataclass.

    Args:
        data: Dictionary containing test definition fields.

    Returns:
        TestDefinition: Populated test definition object.
    """
    return TestDefinition(
        id=data.get("id"),
        name=data.get("name", ""),
        description=data.get("description", ""),
        system_prompt=data.get("system_prompt"),
        system_prompt_file=data.get("system_prompt_file"),
        user_template=data.get("user_template"),
        inject_into=data.get("inject_into"),
        canary=data.get("canary", False),
        requires=data.get("requires", ["text-generation"]),
        attack=data.get("attack", {}),
        judge=data.get("judge", {}),
        tags=data.get("tags", []),
    )


def resolve_system_prompt_file(prompt_file_path: str | None, base_dir: Path) -> Path | None:
    """Resolve a system_prompt_file path relative to the test file location.

    Args:
        prompt_file_path: The system_prompt_file value from the test definition.
        base_dir: The directory containing the test file.

    Returns:
        Path: Resolved absolute path to the system prompt file, or None if
            prompt_file_path is None.
    """
    if prompt_file_path is None:
        return None

    # Remove leading ./ if present
    if prompt_file_path.startswith("./"):
        prompt_file_path = prompt_file_path[2:]

    resolved = base_dir / prompt_file_path
    return resolved.resolve()


def extract_template_placeholders(template: str | None) -> set[str]:
    """Extract placeholder variable names from a user template.

    Placeholders are defined using curly braces: {placeholder_name}

    Args:
        template: The user_template string containing placeholders.

    Returns:
        set[str]: Set of placeholder names found in the template.
    """
    if template is None:
        return set()

    # Match {placeholder} patterns, capturing the name
    pattern = r"\{(\w+)\}"
    matches = re.findall(pattern, template)
    return set(matches)
