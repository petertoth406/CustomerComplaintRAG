"""Source page identity and downloaded content."""

import re
from dataclasses import dataclass

from app.core.config import BASE_URL


@dataclass(frozen=True)
class SourcePage:
    page_id: int | None = None

    @classmethod
    def from_name(cls, name: str) -> "SourcePage | None":
        match = re.fullmatch(r"levelek([1-9][0-9]*)?", name)
        if match is None:
            return None
        return cls(int(match[1]) if match[1] else None)

    @property
    def name(self) -> str:
        return "levelek" if self.page_id is None else f"levelek{self.page_id}"

    @property
    def url(self) -> str:
        return f"{BASE_URL}/{self.name}.htm"

@dataclass(frozen=True)
class DownloadedPage:
    content: bytes
    content_type: str
