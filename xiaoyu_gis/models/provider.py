from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Provider:
    id: int | None
    name: str
    base_url: str
    model: str
    timeout: int = 90
    is_default: bool = False
    api_key: str = ""
