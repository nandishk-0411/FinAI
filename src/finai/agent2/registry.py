"""Registry lookup seam. v1 reads data/mock_registry.json; a real one would call a live API."""

import json
from pathlib import Path
from typing import Protocol

DEFAULT_REGISTRY = Path(__file__).parents[3] / "data" / "mock_registry.json"


class RegistryTimeout(Exception):
    pass


class RegistryDataSource(Protocol):
    def lookup(self, pan: str) -> dict | None:
        """The entity record for a business PAN, None if unknown. May raise on timeout/error."""


class MockRegistry:
    def __init__(self, path: Path = DEFAULT_REGISTRY):
        self.entities = json.loads(Path(path).read_text(encoding="utf-8"))["entities"]

    def lookup(self, pan: str) -> dict | None:
        return self.entities.get(pan)
