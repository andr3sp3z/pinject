"""Tests for the config module."""

import os
import tempfile
from pathlib import Path

import pytest
import yaml

from pinject.config import (
    ConfigError,
    PinjectConfig,
    load_config,
)


class TestLoadConfigFromYaml:
    """Tests for loading config from YAML files."""

    def test_load_config_from_yaml(self, tmp_path: Path) -> None:
        """Test loading a complete valid configuration from YAML."""
        config_content = """
openrouter:
  api_key: test-api-key-12345

judge:
  model: gpt-4o-mini
  prompt: extraction

sampling:
  iterations: 10

tests:
  paths:
    - ./tests/**/*.yaml
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        assert isinstance(config, PinjectConfig)
        assert config.openrouter.api_key == "test-api-key-12345"
        assert config.judge.model == "gpt-4o-mini"
        assert config.judge.prompt == "extraction"
        assert config.sampling.iterations == 10
        assert config.tests.paths == ["./tests/**/*.yaml"]

    def test_load_config_file_not_found(self) -> None:
        """Test that loading a non-existent config file raises an error."""
        with pytest.raises(ConfigError, match="Config file not found"):
            load_config(Path("/nonexistent/path/pinject.yaml"))

    def test_load_config_invalid_yaml(self, tmp_path: Path) -> None:
        """Test that invalid YAML content raises an error."""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text("invalid: yaml: content: [")

        with pytest.raises(ConfigError, match="Invalid YAML"):
            load_config(config_file)


class TestEnvVarSubstitution:
    """Tests for environment variable substitution in config."""

    def test_env_var_substitution(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that ${VAR_NAME} syntax is replaced with env var values."""
        monkeypatch.setenv("OPENROUTER_API_KEY", "secret-key-from-env")
        monkeypatch.setenv("CUSTOM_MODEL", "claude-3-opus")

        config_content = """
openrouter:
  api_key: ${OPENROUTER_API_KEY}

judge:
  model: ${CUSTOM_MODEL}
  prompt: extraction

sampling:
  iterations: 5

tests:
  paths:
    - ./tests/**/*.yaml
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        assert config.openrouter.api_key == "secret-key-from-env"
        assert config.judge.model == "claude-3-opus"

    def test_env_var_substitution_missing_var(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that missing env vars raise an error."""
        monkeypatch.delenv("NONEXISTENT_VAR", raising=False)

        config_content = """
openrouter:
  api_key: ${NONEXISTENT_VAR}

judge:
  model: gpt-4o-mini
  prompt: extraction
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="Environment variable.*not set"):
            load_config(config_file)

    def test_env_var_substitution_with_default(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that ${VAR:-default} syntax provides defaults."""
        monkeypatch.delenv("OPTIONAL_VAR", raising=False)

        config_content = """
openrouter:
  api_key: test-key

judge:
  model: ${OPTIONAL_VAR:-gpt-4o-mini}
  prompt: extraction
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        assert config.judge.model == "gpt-4o-mini"

    def test_env_var_substitution_partial_string(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test env var substitution within a larger string."""
        monkeypatch.setenv("API_KEY_PREFIX", "sk-")
        monkeypatch.setenv("API_KEY_SUFFIX", "12345")

        config_content = """
openrouter:
  api_key: ${API_KEY_PREFIX}secret${API_KEY_SUFFIX}

judge:
  model: gpt-4o-mini
  prompt: extraction
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        assert config.openrouter.api_key == "sk-secret12345"


class TestConfigDefaults:
    """Tests for default values in config."""

    def test_config_defaults(self, tmp_path: Path) -> None:
        """Test that missing optional fields get sensible defaults."""
        # Minimal config with only required fields
        config_content = """
openrouter:
  api_key: test-api-key
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        # Check defaults are applied
        assert config.judge.model == "google/gemini-2.5-flash"
        assert config.judge.prompt == "extraction"
        assert config.sampling.iterations == 10
        assert config.tests.paths == ["./tests/**/*.yaml"]

    def test_config_partial_override(self, tmp_path: Path) -> None:
        """Test that partial config merges with defaults."""
        config_content = """
openrouter:
  api_key: test-api-key

judge:
  model: custom-model

sampling:
  iterations: 25
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        config = load_config(config_file)

        # Overridden values
        assert config.judge.model == "custom-model"
        assert config.sampling.iterations == 25

        # Default values still applied for non-specified fields
        assert config.judge.prompt == "extraction"
        assert config.tests.paths == ["./tests/**/*.yaml"]


class TestInvalidConfigRaises:
    """Tests for invalid configuration handling."""

    def test_invalid_config_raises_missing_api_key(self, tmp_path: Path) -> None:
        """Test that missing required api_key raises an error."""
        config_content = """
judge:
  model: gpt-4o-mini
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="openrouter.api_key.*required"):
            load_config(config_file)

    def test_invalid_config_raises_wrong_type_iterations(self, tmp_path: Path) -> None:
        """Test that wrong type for iterations raises an error."""
        config_content = """
openrouter:
  api_key: test-key

sampling:
  iterations: "not a number"
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="iterations.*integer"):
            load_config(config_file)

    def test_invalid_config_raises_negative_iterations(self, tmp_path: Path) -> None:
        """Test that negative iterations raises an error."""
        config_content = """
openrouter:
  api_key: test-key

sampling:
  iterations: -5
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="iterations.*positive"):
            load_config(config_file)

    def test_invalid_config_raises_empty_paths(self, tmp_path: Path) -> None:
        """Test that empty tests.paths raises an error when explicitly set."""
        config_content = """
openrouter:
  api_key: test-key

tests:
  paths: []
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="tests.paths.*empty"):
            load_config(config_file)

    def test_invalid_config_raises_paths_wrong_type(self, tmp_path: Path) -> None:
        """Test that wrong type for paths raises an error."""
        config_content = """
openrouter:
  api_key: test-key

tests:
  paths: "./single-string-not-list"
"""
        config_file = tmp_path / "pinject.yaml"
        config_file.write_text(config_content)

        with pytest.raises(ConfigError, match="tests.paths.*list"):
            load_config(config_file)
