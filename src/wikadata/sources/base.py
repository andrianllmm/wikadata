"""The interface every source module implements."""

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..cache import Inputs
from ..registry import Registry
from ..schema import Record


@dataclass(frozen=True)
class Context:
    cache: Path
    registry: Registry
    refresh: bool = False


@dataclass
class Stats:
    skipped: Counter[str] = field(default_factory=Counter)
    unmatched: Counter[str] = field(default_factory=Counter)


class Source(Protocol):
    NAME: str
    LICENSE: str
    KIND: str
    """`words` or `sentences`."""
    ARCHIVE: str
    """The release archive this source's records go to. Share-alike data gets its own."""

    def fetch(self, ctx: Context) -> Inputs:
        """Fill `ctx.cache / NAME` and describe it. Large downloads go in its `raw/` folder,
        which releases leave out."""

    def parse(self, ctx: Context, inputs: Inputs, stats: Stats) -> Iterator[Record]:
        """Yield records. One without an `id` gets a hash of its content as id."""

    def attribution(self, ctx: Context, records: Iterable[Record]) -> str:
        """Markdown credit covering `records`."""
