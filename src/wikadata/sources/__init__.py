from . import abvd, kaikki, tatoeba
from .base import Context, Source, Stats

SOURCES: dict[str, Source] = {source.NAME: source for source in (abvd, kaikki, tatoeba)}

__all__ = ["SOURCES", "Context", "Source", "Stats"]
