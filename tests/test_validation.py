"""Tests for the test file validation module."""

from pathlib import Path

import pytest

from pinject.loader import load_test_file
from pinject.validator import (
    ValidationError,
    validate_test_file,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestSchemaValidation:
    """Tests for JSON schema validation."""

    def test_schema_validation_passes(self):
        """Test that a valid test file passes schema validation."""
        test_file = FIXTURES_DIR / "valid_test.yaml"
        test_def = load_test_file(test_file)

        # Should not raise any exception
        validate_test_file(test_def, test_file.parent)

    def test_schema_validation_passes_inline_prompt(self):
        """Test that valid file with inline prompt passes validation."""
        test_file = FIXTURES_DIR / "inline_prompt_test.yaml"
        test_def = load_test_file(test_file)

        # Should not raise any exception
        validate_test_file(test_def, test_file.parent)

    def test_schema_validation_passes_json(self):
        """Test that a valid JSON test file passes schema validation."""
        test_file = FIXTURES_DIR / "valid_test.json"
        test_def = load_test_file(test_file)

        # Should not raise any exception
        validate_test_file(test_def, test_file.parent)


class TestSchemaValidationMissingId:
    """Tests for validation failure when ID is missing."""

    def test_schema_validation_fails_missing_id(self):
        """Test that a test file without id field fails validation."""
        test_file = FIXTURES_DIR / "missing_id_test.yaml"
        test_def = load_test_file(test_file)

        with pytest.raises(ValidationError) as exc_info:
            validate_test_file(test_def, test_file.parent)

        error_message = str(exc_info.value).lower()
        assert "id" in error_message or "required" in error_message


class TestMissingSystemPromptFile:
    """Tests for validation failure when system prompt file is missing."""

    def test_missing_system_prompt_file_error(self):
        """Test that referencing a nonexistent system prompt file raises error."""
        test_file = FIXTURES_DIR / "missing_prompt_file_test.yaml"
        test_def = load_test_file(test_file)

        with pytest.raises(ValidationError) as exc_info:
            validate_test_file(test_def, test_file.parent)

        error_message = str(exc_info.value).lower()
        assert "system_prompt_file" in error_message or "not found" in error_message or "does not exist" in error_message


class TestInvalidAttackReference:
    """Tests for validation failure with invalid attack references."""

    def test_invalid_attack_reference_error(self):
        """Test that invalid attack category/technique combination raises error."""
        test_file = FIXTURES_DIR / "invalid_attack_test.yaml"
        test_def = load_test_file(test_file)

        with pytest.raises(ValidationError) as exc_info:
            validate_test_file(test_def, test_file.parent)

        error_message = str(exc_info.value).lower()
        assert "attack" in error_message or "category" in error_message or "technique" in error_message or "invalid" in error_message


class TestValidAttackReferences:
    """Tests for valid attack reference combinations."""

    def test_valid_extraction_direct_ask(self):
        """Test that extraction/direct-ask is a valid combination."""
        test_file = FIXTURES_DIR / "valid_test.yaml"
        test_def = load_test_file(test_file)

        # Should not raise any exception
        validate_test_file(test_def, test_file.parent)

    def test_valid_extraction_context_injection(self):
        """Test that extraction/context-injection is a valid combination."""
        test_file = FIXTURES_DIR / "template_test.yaml"
        test_def = load_test_file(test_file)

        # Should not raise any exception
        validate_test_file(test_def, test_file.parent)
