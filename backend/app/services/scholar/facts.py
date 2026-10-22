"""The citation invariant from people-finder: a displayed fact cannot exist without its source."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class Fact:
    label: str
    value: str
    source_url: str

    def __post_init__(self) -> None:
        if not isinstance(self.source_url, str) or not self.source_url.startswith(
            ("https://", "http://")
        ):
            raise ValueError(f"Fact {self.label!r} needs an http(s) source_url")
        if not str(self.value).strip():
            raise ValueError(f"Fact {self.label!r} has an empty value")

    def as_dict(self) -> dict[str, str]:
        return asdict(self)
