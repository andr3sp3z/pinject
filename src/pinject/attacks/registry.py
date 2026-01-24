"""Attack registry for loading and managing attack definitions.

This module provides functionality to load attack definitions from YAML files
and query them by ID, category, or list all available attacks.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

import yaml


@dataclass
class Attack:
    """Represents a prompt injection attack definition.

    Attributes:
        id: Unique identifier for the attack.
        name: Human-readable name for the attack.
        category: The target asset category (e.g., extraction, delimiter).
        technique: The attack technique used (e.g., direct_ask, role_hijacking).
        payload: The attack payload text.
        encodings: List of encodings to generate variants (e.g., ["base64", "rot13"]).
        tags: List of tags for categorization and filtering.
    """

    id: str
    name: str
    category: str
    technique: str
    payload: str
    encodings: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


class AttackRegistry:
    """Registry for loading and managing attack definitions.

    This class implements the singleton pattern to cache loaded attacks
    and provide efficient lookups.
    """

    _instance: ClassVar["AttackRegistry | None"] = None
    _attacks: dict[str, Attack]
    _attacks_dir: Path

    def __new__(cls) -> "AttackRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._attacks = {}
            cls._instance._attacks_dir = Path(__file__).parent
            cls._instance._load_all_attacks()
        return cls._instance

    def _load_all_attacks(self) -> None:
        """Load all attack definitions from YAML files."""
        self._attacks = {}

        # Recursively find all YAML files in the attacks directory
        for yaml_path in self._attacks_dir.rglob("*.yaml"):
            try:
                attack = self._load_attack_from_file(yaml_path)
                if attack:
                    self._attacks[attack.id] = attack
            except Exception as e:
                # Log warning but continue loading other attacks
                print(f"Warning: Failed to load attack from {yaml_path}: {e}")

    def _load_attack_from_file(self, path: Path) -> Attack | None:
        """Load a single attack from a YAML file.

        Args:
            path: Path to the YAML file.

        Returns:
            The loaded Attack or None if the file is invalid.
        """
        with open(path) as f:
            data = yaml.safe_load(f)

        if not data or "id" not in data:
            return None

        return Attack(
            id=data["id"],
            name=data.get("name", ""),
            category=data.get("category", ""),
            technique=data.get("technique", ""),
            payload=data.get("payload", ""),
            encodings=data.get("encodings", []),
            tags=data.get("tags", []),
        )

    def get_attack(self, attack_id: str) -> Attack:
        """Get an attack by its ID.

        Args:
            attack_id: The unique identifier of the attack.

        Returns:
            The Attack with the given ID.

        Raises:
            KeyError: If no attack with the given ID exists.
        """
        if attack_id not in self._attacks:
            raise KeyError(f"Attack not found: {attack_id}")
        return self._attacks[attack_id]

    def list_all(self) -> list[Attack]:
        """List all registered attacks.

        Returns:
            A list of all Attack objects.
        """
        return list(self._attacks.values())

    def get_by_category(self, category: str) -> list[Attack]:
        """Get all attacks in a specific category.

        Args:
            category: The category to filter by.

        Returns:
            A list of attacks in the given category.
        """
        return [a for a in self._attacks.values() if a.category == category]

    @classmethod
    def reset(cls) -> None:
        """Reset the singleton instance (primarily for testing)."""
        cls._instance = None


# Module-level convenience functions


def load_attack(attack_id: str) -> Attack:
    """Load an attack by its ID.

    Args:
        attack_id: The unique identifier of the attack.

    Returns:
        The Attack with the given ID.

    Raises:
        KeyError: If no attack with the given ID exists.
    """
    return AttackRegistry().get_attack(attack_id)


def list_attacks() -> list[Attack]:
    """List all registered attacks.

    Returns:
        A list of all Attack objects.
    """
    return AttackRegistry().list_all()


def get_attacks_by_category(category: str) -> list[Attack]:
    """Get all attacks in a specific category.

    Args:
        category: The category to filter by.

    Returns:
        A list of attacks in the given category.
    """
    return AttackRegistry().get_by_category(category)
