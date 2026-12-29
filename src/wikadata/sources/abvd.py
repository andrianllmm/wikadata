"""Austronesian Basic Vocabulary Database: wordlists for a 210-concept list."""

import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from ..cache import Input, Inputs, count_rows, download_pinned, load_inputs, read_csv, save_inputs
from ..errors import WikadataError
from ..schema import Record
from .base import Context, Stats

NAME = "abvd"
LICENSE = "CC-BY-4.0"
KIND = "words"
ARCHIVE = "cc-by"

VERSION = "v1.0"
BASE_URL = f"https://raw.githubusercontent.com/lexibank/abvd/{VERSION}/cldf/"
SITE = "https://abvd.eva.mpg.de/austronesian/"
CHECKSUMS = {
    "forms.csv": "309f07076eb49d6c993891db7a1435bab56feafc8be1053edfff15085d7c51db",
    "languages.csv": "bbf1ef69846c900b817de00a0f2ec5bc86bfeac4d7281c26d9faf409d18f443c",
    "parameters.csv": "41c4a03511208b2f946e3a6ed46cf6a1b8d14e9c5c6afee432d3c900758e655b",
    "contributions.csv": "890b2bd675a355774abf586b5f0d2d31d1375d64b0d06416c8c4232a296030f4",
    "sources.bib": "22bb79741d3dc441dff9f50b8fba8628869fef8ad66eaa1c3990c44c42498027",
}


def fetch(ctx: Context) -> Inputs:
    directory = ctx.cache / NAME
    if not ctx.refresh and (cached := load_inputs(directory)):
        return cached
    inputs = []
    for name, checksum in CHECKSUMS.items():
        path = directory / name
        download_pinned(BASE_URL + name, path, checksum, ctx.refresh)
        records = count_rows(path) if name.endswith(".csv") else len(_bibliography(path))
        inputs.append(Input(NAME, BASE_URL + name, VERSION, checksum, LICENSE, records))
    result = Inputs(inputs, dict(CHECKSUMS))
    save_inputs(directory, result)
    return result


def parse(ctx: Context, inputs: Inputs, stats: Stats) -> Iterator[Record]:
    directory = ctx.cache / NAME
    wordlists = {
        row["ID"]: (ctx.registry.resolve(NAME, row["Glottocode"], row["ISO639P3code"]), row)
        for row in read_csv(
            directory / "languages.csv", ("ID", "Name", "Glottocode", "ISO639P3code")
        )
    }
    glosses = {
        row["ID"]: row["Name"] for row in read_csv(directory / "parameters.csv", ("ID", "Name"))
    }
    columns = ("ID", "Language_ID", "Parameter_ID", "Form", "Comment", "Source", "Loan")
    for row in read_csv(directory / "forms.csv", columns):
        wordlist = row["Language_ID"]
        lang, details = wordlists[wordlist]
        if lang is None:
            stats.unmatched[details["ISO639P3code"] or details["Glottocode"] or "unknown"] += 1
            continue
        gloss = glosses[row["Parameter_ID"]]
        # A few forms are only a placeholder such as "?".
        if not any(character.isalpha() for character in row["Form"]):
            stats.skipped["no_word"] += 1
            continue
        if not gloss:
            stats.skipped["no_gloss"] += 1
            continue
        if row["Loan"] not in ("true", "false", ""):
            raise WikadataError(f"ABVD form {row['ID']}: unexpected Loan value {row['Loan']!r}")
        yield {
            "id": f"{NAME}:{row['ID']}",
            "lang": lang,
            "source": NAME,
            "source_lang": wordlist,
            "source_url": f"{SITE}language.php?id={wordlist}",
            "license": LICENSE,
            "word": row["Form"],
            "senses": [{"gloss": gloss}],
            "loan": row["Loan"] == "true",
            "note": row["Comment"],
            "citation": row["Source"],
        }


def attribution(ctx: Context, records: Iterable[Record]) -> str:
    directory = ctx.cache / NAME
    used: dict[str, str] = {}
    keys: set[str] = set()
    for record in records:
        used[record["source_lang"]] = record["lang"]
        keys.update(key.strip() for key in record.get("citation", "").split(";") if key.strip())
    contributions = {row["ID"]: row for row in read_csv(directory / "contributions.csv", ("ID",))}
    bibliography = _bibliography(directory / "sources.bib")
    lines = [
        "## Austronesian Basic Vocabulary Database (ABVD)",
        "",
        "Records with `source` set to `abvd`. License: "
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).",
        "",
        "- Greenhill, S.J., Blust, R., & Gray, R.D. (2008). The Austronesian Basic Vocabulary "
        "Database: From Bioinformatics to Lexomics. *Evolutionary Bioinformatics*, 4:271-283.",
        f"- CLDF release: [lexibank/abvd {VERSION}]"
        f"(https://github.com/lexibank/abvd/releases/tag/{VERSION})",
        f"- Website: {SITE}",
        "",
        "### Wordlists",
        "",
        "| Wordlist | Name | Language | Source | Entered by |",
        "| --- | --- | --- | --- | --- |",
    ]
    for wordlist in sorted(used, key=int):
        row = contributions[wordlist]
        credit = "; ".join(
            text for text in (row["Source_Comment"].strip(), row["Citation"].strip()) if text
        )
        cells = (row["Name"], used[wordlist], credit, row["Contributor"])
        lines.append(
            f"| [{wordlist}]({SITE}language.php?id={wordlist}) | "
            + " | ".join(map(_cell, cells))
            + " |"
        )
    lines += ["", "### Bibliography", "", "Keys match the `citation` field.", ""]
    lines += [f"- `{key}`: {bibliography[key]}" for key in sorted(keys, key=_natural)]
    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _natural(key: str) -> tuple[int, str]:
    return (0, key.zfill(12)) if key.isdigit() else (1, key)


def _bibliography(path: Path) -> dict[str, str]:
    """Format each BibTeX entry as one line of text."""
    result = {}
    for entry in re.split(r"^@", path.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]:
        head = re.match(r"\w+\{([^,]+),", entry)
        if not head:
            raise WikadataError(f"cannot read BibTeX entry in {path}: {entry[:60]!r}")
        pairs = re.findall(r"^\s+(\w+) = \{(.*?)\},?$", entry, flags=re.MULTILINE | re.DOTALL)
        values = {name.lower(): " ".join(re.sub(r"[{}]", "", v).split()) for name, v in pairs}
        year = f"({values['year']})" if values.get("year") else ""
        author = values.get("author") or values.get("editor", "")
        people = " ".join(part for part in (author.replace(" and ", "; "), year) if part)
        venue = (
            values.get("journal")
            or values.get("booktitle")
            or values.get("publisher")
            or values.get("school")
            or values.get("howpublished")
            or ""
        )
        parts = (people, values.get("title", ""), venue, values.get("note", ""))
        result[head[1]] = ". ".join(part.rstrip(".") for part in parts if part) + "."
    return result
