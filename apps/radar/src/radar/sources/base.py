from typing import Protocol

from radar.models import Story


class Source(Protocol):
    name: str

    def fetch(self, limit: int) -> list[Story]: ...
