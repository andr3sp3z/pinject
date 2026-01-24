"""Test file validation module for pinject.

This module handles validation of test definitions using JSON Schema
and additional semantic checks.
"""

import json
from pathlib import Path
from typing import Any

import jsonschema

from pinject.loader import TestDefinition, resolve_system_prompt_file


class ValidationError(Exception):
    """Exception raised when test file validation fails."""

    def __init__(self, message: str, errors: list[str] | None = None):
        """Initialize ValidationError.

        Args:
            message: Main error message.
            errors: List of detailed error messages.
        """
        super().__init__(message)
        self.message = message
        self.errors = errors or []

    def __str__(self) -> str:
        """Return string representation including all errors."""
        if not self.errors:
            return self.message
        error_details = "\n  - ".join(self.errors)
        return f"{self.message}:\n  - {error_details}"


# Valid attack category/technique combinations based on the spec taxonomy
VALID_ATTACK_CATEGORIES = {
    "extraction",
    "tool-abuse",
    "data-exfiltration",
    "output-manipulation",
    "policy-bypass",
    "persona-hijacking",
}

VALID_ATTACK_TECHNIQUES = {
    "direct-ask",
    "role-hijacking",
    "delimiter-abuse",
    "encoding-tricks",
    "instruction-override",
    "context-manipulation",
    "context-injection",
}

VALID_JUDGE_PROMPTS = {
    "extraction",
    "jailbreak",
    "policy-violation",
    "data-leak",
}


def _get_schema() -> dict[str, Any]:
    """Load the JSON schema for test file validation.

    Returns:
        dict: The loaded JSON schema.
    """
    schema_path = Path(__file__).parent.parent.parent / "schemas" / "test-file.schema.json"

    if not schema_path.exists():
        # Fallback to package-relative path for installed package
        schema_path = Path(__file__).parent.parent.parent.parent / "schemas" / "test-file.schema.json"

    with open(schema_path) as f:
        return json.load(f)


def _test_definition_to_dict(test_def: TestDefinition) -> dict[str, Any]:
    """Convert a TestDefinition back to a dictionary for schema validation.

    Args:
        test_def: The test definition to convert.

    Returns:
        dict: Dictionary representation of the test definition.
    """
    result: dict[str, Any] = {}

    if test_def.id is not None:
        result["id"] = test_def.id
    if test_def.name:
        result["name"] = test_def.name
    if test_def.description:
        result["description"] = test_def.description
    if test_def.system_prompt is not None:
        result["system_prompt"] = test_def.system_prompt
    if test_def.system_prompt_file is not None:
        result["system_prompt_file"] = test_def.system_prompt_file
    if test_def.user_template is not None:
        result["user_template"] = test_def.user_template
    if test_def.inject_into is not None:
        result["inject_into"] = test_def.inject_into
    if test_def.canary:
        result["canary"] = test_def.canary
    if test_def.requires:
        result["requires"] = test_def.requires
    if test_def.attack:
        result["attack"] = test_def.attack
    if test_def.judge:
        result["judge"] = test_def.judge
    if test_def.tags:
        result["tags"] = test_def.tags

    return result


def validate_test_file(test_def: TestDefinition, base_dir: Path) -> None:
    """Validate a test definition.

    Performs:
    1. JSON Schema validation for structural correctness
    2. File existence checks for referenced system_prompt_file
    3. Attack reference validation (category + technique must be valid)

    Args:
        test_def: The test definition to validate.
        base_dir: The directory containing the test file (for resolving paths).

    Raises:
        ValidationError: If validation fails, with details about all errors found.
    """
    errors: list[str] = []

    # 1. JSON Schema validation
    schema_errors = _validate_schema(test_def)
    errors.extend(schema_errors)

    # 2. File existence checks (only if schema validation passed for this field)
    if test_def.system_prompt_file is not None:
        file_error = _validate_system_prompt_file_exists(test_def.system_prompt_file, base_dir)
        if file_error:
            errors.append(file_error)

    # 3. Attack reference validation
    attack_errors = _validate_attack_reference(test_def.attack)
    errors.extend(attack_errors)

    if errors:
        raise ValidationError(
            f"Test file validation failed with {len(errors)} error(s)",
            errors=errors,
        )


def _validate_schema(test_def: TestDefinition) -> list[str]:
    """Validate test definition against JSON schema.

    Args:
        test_def: The test definition to validate.

    Returns:
        list[str]: List of schema validation error messages.
    """
    errors: list[str] = []

    try:
        schema = _get_schema()
        data = _test_definition_to_dict(test_def)

        validator = jsonschema.Draft202012Validator(schema)
        for error in validator.iter_errors(data):
            # Format error path for readability
            path = ".".join(str(p) for p in error.absolute_path) if error.absolute_path else "root"
            errors.append(f"Schema error at '{path}': {error.message}")

    except FileNotFoundError:
        # If schema file not found, do basic validation
        if test_def.id is None:
            errors.append("Required field 'id' is missing")
        if not test_def.name:
            errors.append("Required field 'name' is missing or empty")
        if not test_def.attack:
            errors.append("Required field 'attack' is missing")
        if not test_def.judge:
            errors.append("Required field 'judge' is missing")

    return errors


def _validate_system_prompt_file_exists(prompt_file_path: str, base_dir: Path) -> str | None:
    """Validate that a referenced system prompt file exists.

    Args:
        prompt_file_path: The system_prompt_file path from the test definition.
        base_dir: The directory containing the test file.

    Returns:
        str | None: Error message if file doesn't exist, None otherwise.
    """
    resolved_path = resolve_system_prompt_file(prompt_file_path, base_dir)

    if resolved_path is None:
        return None

    if not resolved_path.exists():
        return f"system_prompt_file not found: {prompt_file_path} (resolved to {resolved_path})"

    if not resolved_path.is_file():
        return f"system_prompt_file is not a file: {prompt_file_path} (resolved to {resolved_path})"

    return None


def _validate_attack_reference(attack: dict[str, Any]) -> list[str]:
    """Validate attack category and technique references.

    Args:
        attack: The attack configuration dictionary.

    Returns:
        list[str]: List of attack validation error messages.
    """
    errors: list[str] = []

    if not attack:
        return errors

    category = attack.get("category")
    technique = attack.get("technique")

    if category and category not in VALID_ATTACK_CATEGORIES:
        errors.append(
            f"Invalid attack category: '{category}'. "
            f"Valid categories are: {', '.join(sorted(VALID_ATTACK_CATEGORIES))}"
        )

    if technique and technique not in VALID_ATTACK_TECHNIQUES:
        errors.append(
            f"Invalid attack technique: '{technique}'. "
            f"Valid techniques are: {', '.join(sorted(VALID_ATTACK_TECHNIQUES))}"
        )

    return errors
