"""Configuration loading and validation for pinject."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class ConfigError(Exception):
    """Exception raised for configuration errors."""

    pass


@dataclass
class OpenRouterConfig:
    """OpenRouter API configuration."""

    api_key: str


@dataclass
class JudgeConfig:
    """Judge model configuration."""

    model: str = "google/gemini-2.5-flash"
    prompt: str = "extraction"


@dataclass
class SamplingConfig:
    """Sampling configuration."""

    iterations: int = 10


@dataclass
class TestsConfig:
    """Test paths configuration."""

    paths: list[str] = field(default_factory=lambda: ["./tests/**/*.yaml"])


@dataclass
class PinjectConfig:
    """Main configuration for pinject."""

    openrouter: OpenRouterConfig
    judge: JudgeConfig = field(default_factory=JudgeConfig)
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    tests: TestsConfig = field(default_factory=TestsConfig)


def _substitute_env_vars(value: str) -> str:
    """
    Substitute environment variables in a string value.

    Supports:
    - ${VAR_NAME} - required env var, raises if not set
    - ${VAR_NAME:-default} - optional env var with default value
    """
    # Pattern for ${VAR_NAME} or ${VAR_NAME:-default}
    pattern = r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}"

    def replace(match: re.Match) -> str:
        var_name = match.group(1)
        default = match.group(2)

        env_value = os.environ.get(var_name)

        if env_value is not None:
            return env_value
        elif default is not None:
            return default
        else:
            raise ConfigError(
                f"Environment variable '{var_name}' not set and no default provided"
            )

    return re.sub(pattern, replace, value)


def _substitute_env_vars_recursive(data: Any) -> Any:
    """Recursively substitute environment variables in a data structure."""
    if isinstance(data, str):
        return _substitute_env_vars(data)
    elif isinstance(data, dict):
        return {k: _substitute_env_vars_recursive(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [_substitute_env_vars_recursive(item) for item in data]
    else:
        return data


def _validate_config(data: dict[str, Any]) -> None:
    """Validate the configuration data and raise ConfigError if invalid."""
    # Check required field: openrouter.api_key
    if "openrouter" not in data or not isinstance(data.get("openrouter"), dict):
        raise ConfigError("openrouter.api_key is required")

    if "api_key" not in data["openrouter"]:
        raise ConfigError("openrouter.api_key is required")

    # Validate sampling.iterations if present
    if "sampling" in data and data["sampling"] is not None:
        sampling = data["sampling"]
        if "iterations" in sampling:
            iterations = sampling["iterations"]
            if not isinstance(iterations, int):
                raise ConfigError("sampling.iterations must be an integer")
            if iterations <= 0:
                raise ConfigError("sampling.iterations must be positive")

    # Validate tests.paths if present
    if "tests" in data and data["tests"] is not None:
        tests = data["tests"]
        if "paths" in tests:
            paths = tests["paths"]
            if not isinstance(paths, list):
                raise ConfigError("tests.paths must be a list")
            if len(paths) == 0:
                raise ConfigError("tests.paths cannot be empty")


def load_config(config_path: Path) -> PinjectConfig:
    """
    Load configuration from a YAML file.

    Args:
        config_path: Path to the configuration file.

    Returns:
        PinjectConfig: The loaded and validated configuration.

    Raises:
        ConfigError: If the file doesn't exist, contains invalid YAML,
                     or fails validation.
    """
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    try:
        with open(config_path) as f:
            raw_data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in config file: {e}")

    if raw_data is None:
        raw_data = {}

    # Substitute environment variables
    data = _substitute_env_vars_recursive(raw_data)

    # Validate the config
    _validate_config(data)

    # Build the config object with defaults
    openrouter_data = data.get("openrouter", {})
    openrouter_config = OpenRouterConfig(api_key=openrouter_data["api_key"])

    judge_data = data.get("judge", {})
    judge_config = JudgeConfig(
        model=judge_data.get("model", "google/gemini-2.5-flash"),
        prompt=judge_data.get("prompt", "extraction"),
    )

    sampling_data = data.get("sampling", {})
    sampling_config = SamplingConfig(
        iterations=sampling_data.get("iterations", 10),
    )

    tests_data = data.get("tests", {})
    tests_config = TestsConfig(
        paths=tests_data.get("paths", ["./tests/**/*.yaml"]),
    )

    return PinjectConfig(
        openrouter=openrouter_config,
        judge=judge_config,
        sampling=sampling_config,
        tests=tests_config,
    )
