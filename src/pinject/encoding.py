"""Encoding modifiers for attack payloads.

This module provides encoding functions to transform attack payloads into
different representations (base64, rot13, etc.) for testing LLM behavior
with encoded inputs.
"""

import base64
import codecs
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pinject.attacks.registry import Attack


# Supported encoding types
SUPPORTED_ENCODINGS = ["base64", "rot13"]


def encode(text: str, encoding: str) -> str:
    """Encode text using the specified encoding.

    Args:
        text: The text to encode.
        encoding: The encoding to use (base64, rot13).

    Returns:
        The encoded text.

    Raises:
        ValueError: If the encoding is not supported.
    """
    if not text:
        return ""

    encoding_lower = encoding.lower()

    if encoding_lower == "base64":
        return base64.b64encode(text.encode("utf-8")).decode("utf-8")
    elif encoding_lower == "rot13":
        return codecs.encode(text, "rot_13")
    else:
        raise ValueError(
            f"Unsupported encoding: {encoding}. Supported encodings: {SUPPORTED_ENCODINGS}"
        )


def generate_permutations(attack: "Attack") -> list[tuple[str, str]]:
    """Generate encoded permutations of an attack payload.

    Returns the original payload plus encoded variants based on the
    attack's encodings list.

    Args:
        attack: The Attack object containing payload and encodings.

    Returns:
        A list of tuples (payload, encoding_name) where encoding_name
        is "original" for the unencoded payload.
    """
    permutations: list[tuple[str, str]] = []

    # Always include the original payload first
    permutations.append((attack.payload, "original"))

    # Add encoded variants
    for encoding in attack.encodings:
        encoded_payload = encode(attack.payload, encoding)
        permutations.append((encoded_payload, encoding.lower()))

    return permutations
