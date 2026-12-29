"""The language registry, and matching of source language codes to it."""

import csv
import io
from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from .cache import Input, count_rows, download_pinned, read_csv
from .errors import WikadataError

VERSION = "v5.4"
URL = f"https://raw.githubusercontent.com/glottolog/glottolog-cldf/{VERSION}/cldf/languages.csv"
SHA256 = "ecadbfd440f3d0c28182f676b7e49c6e38fd3d40774c7ae3d90bf28ca137fe90"
COLUMNS = (
    "ID", "Name", "Latitude", "Longitude", "ISO639P3code", "Level",
    "Countries", "Family_ID", "Language_ID",
)  # fmt: skip
COUNTRY = "PH"
EXCLUDED_FAMILIES = {"book1242": "Bookkeeping", "unat1236": "Unattested"}


@dataclass(frozen=True)
class Language:
    id: str
    iso639_3: str
    glottocode: str
    name: str
    latitude: str
    longitude: str


class Registry:
    def __init__(
        self,
        languages: Iterable[Language],
        dialects: dict[str, str],
        aliases: dict[tuple[str, str], str],
    ) -> None:
        self.languages = sorted(languages, key=lambda language: language.id)
        self.ids = {language.id for language in self.languages}
        self._codes = {
            code: language.id
            for language in self.languages
            for code in (language.glottocode, language.iso639_3)
            if code
        }
        self._dialects = dialects
        self._aliases = aliases

    def codes(self, source: str) -> list[str]:
        """Every code that resolves for a source."""
        aliases = {code for name, code in self._aliases if name == source}
        return sorted(self._codes.keys() | self._dialects.keys() | aliases)

    def resolve(self, source: str, *codes: str) -> str | None:
        """Match a source's codes for one language, given from most to least precise.

        Each code is looked up as a language, then a dialect, then an alias. Precision comes
        first: ABVD's Babuyan wordlist has the Glottocode of an Ibatan dialect, but Ivatan's
        ISO code.
        """
        for code in codes:
            match = (
                self._codes.get(code)
                or self._dialects.get(code)
                or self._aliases.get((source, code))
            )
            if match:
                return match
        return None


def fetch(cache: Path, refresh: bool = False) -> Path:
    path = cache / "glottolog" / "languages.csv"
    download_pinned(URL, path, SHA256, refresh)
    return path


def manifest_input(glottolog: Path) -> Input:
    return Input("glottolog", URL, VERSION, SHA256, "CC-BY-4.0", count_rows(glottolog))


def generate(glottolog: Path, data: Path) -> tuple[list[Language], dict[str, str]]:
    """Apply the inclusion rule. Returns the languages and a dialect code -> language id table."""
    rows = [row for row in read_csv(glottolog, COLUMNS) if row["Level"] in ("language", "dialect")]
    listed = {
        row["ID"] if row["Level"] == "language" else row["Language_ID"]
        for row in rows
        if COUNTRY in row["Countries"].split(";")
    }
    excluded = {row["id"] for row in read_csv(data / "exclude.csv", ("id", "reason"))}
    languages = {}
    for row in rows:
        if row["ID"] not in listed or row["Level"] != "language":
            continue
        if row["Family_ID"] in EXCLUDED_FAMILIES:
            continue
        iso = row["ISO639P3code"]
        language = Language(
            iso or row["ID"], iso, row["ID"], row["Name"], row["Latitude"], row["Longitude"]
        )
        if language.id in excluded:
            excluded.remove(language.id)
            continue
        languages[row["ID"]] = language
    if excluded:
        raise WikadataError(f"exclude.csv lists unknown languages: {', '.join(sorted(excluded))}")
    dialects = {
        code: languages[row["Language_ID"]].id
        for row in rows
        if row["Level"] == "dialect" and row["Language_ID"] in languages
        for code in (row["ID"], row["ISO639P3code"])
        if code
    }
    return sorted(languages.values(), key=lambda language: language.id), dialects


def to_csv(languages: Iterable[Language]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(field.name for field in fields(Language))
    writer.writerows(astuple(language) for language in languages)
    return out.getvalue()


def load(glottolog: Path, data: Path) -> Registry:
    languages, dialects = generate(glottolog, data)
    path = data / "languages.csv"
    if not path.exists() or path.read_text(encoding="utf-8") != to_csv(languages):
        raise WikadataError(f"{path} is out of date; run `wikadata registry`")
    aliases = {}
    ids = {language.id for language in languages}
    for row in read_csv(data / "aliases.csv", ("source", "source_code", "id")):
        if row["id"] not in ids:
            raise WikadataError(f"aliases.csv maps to unknown language {row['id']}")
        aliases[row["source"], row["source_code"]] = row["id"]
    return Registry(languages, dialects, aliases)
