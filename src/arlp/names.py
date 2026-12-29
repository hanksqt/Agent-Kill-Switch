"""The names of nodes, and the IDs of entries (Section 3.2).

The patterns and the shape of the class follow Agent-Border-Router src/abr/names.py, commit
1e014c5.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Self

MAX_NAME = 63  # octets
MAX_NUMBER = 2**32 - 1

_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
_NAME = re.compile(rf"(?:{_LABEL}\.)*(?![0-9-]+\Z){_LABEL}")  # an IP address ends in digits
_ID = re.compile(r"([^/]+)/([1-9][0-9]*)/([0-9a-f]{8})")


def check_name(text: str) -> str:
    """The same text if it can be the name of a node, for example gw1.corp.example."""
    if not _is_name(text):
        raise ValueError(f"not the name of a node: {text!r}")
    return text


def _is_name(text: str) -> bool:
    return len(text) <= MAX_NAME and _NAME.fullmatch(text) is not None


@dataclass(frozen=True, slots=True)
class EntryId:
    """The hash belongs to it: an issuer with an old disk can use a number twice."""

    issuer: str
    number: int
    digest: str  # the first 8 hex digits of the hash

    @classmethod
    def parse(cls, text: str) -> Self:
        found = _ID.fullmatch(text)
        # The length first, because int() refuses a text of more than 4300 digits
        if found and _is_name(found[1]) and len(found[2]) <= 10 and int(found[2]) <= MAX_NUMBER:
            return cls(found[1], int(found[2]), found[3])
        raise ValueError(f"not the ID of an entry: {text!r}")

    def __str__(self) -> str:
        return f"{self.issuer}/{self.number}/{self.digest}"
