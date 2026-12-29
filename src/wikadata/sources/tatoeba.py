"""Tatoeba: sentences and their English translations."""

import bz2
import gzip
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

from ..cache import (
    Input,
    Inputs,
    covers,
    download,
    load_inputs,
    log,
    modified_date,
    save_inputs,
    sha256,
    write_gzip,
)  # fmt: skip
from ..errors import WikadataError
from ..schema import Record
from .base import Context, Stats

NAME = "tatoeba"
LICENSE = "LicenseRef-CC-BY-2.0-FR"
KIND = "sentences"
ARCHIVE = "cc-by"

BASE_URL = "https://downloads.tatoeba.org/exports/per_language/"
SITE = "https://tatoeba.org/en/sentences/show/"
SENTENCES, ENGLISH, LINKS = "sentences.tsv.gz", "english.tsv.gz", "links.tsv.gz"
SENTENCE_COLUMNS, LINK_COLUMNS = 6, 2  # id, language, text, author, added, modified; id, id


def fetch(ctx: Context) -> Inputs:
    directory = ctx.cache / NAME
    if not ctx.refresh and (cached := load_inputs(directory)):
        codes = ctx.registry.codes(NAME)
        if covers(cached, codes, directory):
            return cached
    (directory / "inputs.json").unlink(missing_ok=True)
    raw = directory / "raw"
    index = raw / "index.html"
    download(BASE_URL, index, ctx.refresh)
    available = re.findall(r'href="([a-z_]+)/"', index.read_text(encoding="utf-8"))
    codes = sorted(code for code in available if ctx.registry.resolve(NAME, code))
    if not codes or "eng" not in available:
        raise WikadataError(f"{BASE_URL} no longer lists the expected languages")

    inputs = []

    def get(code: str, name: str, columns: int) -> list[bytes]:
        url, path = f"{BASE_URL}{code}/{name}", raw / name
        download(url, path, ctx.refresh)
        with bz2.open(path, "rb") as f:
            rows = f.readlines()
        if any(row.count(b"\t") != columns - 1 for row in rows):
            raise WikadataError(f"{url} no longer has {columns} columns")
        inputs.append(Input(NAME, url, modified_date(path), sha256(path), LICENSE, len(rows)))
        return rows

    sentences: list[bytes] = []
    links: list[bytes] = []
    for code in codes:
        sentences += get(code, f"{code}_sentences_detailed.tsv.bz2", SENTENCE_COLUMNS)
        links += get(code, f"{code}-eng_links.tsv.bz2", LINK_COLUMNS)
    linked = {row.split(b"\t")[1].strip() for row in links}
    log("filtering Tatoeba's English sentences")
    english = [
        row
        for row in get("eng", "eng_sentences_detailed.tsv.bz2", SENTENCE_COLUMNS)
        if row.split(b"\t", 1)[0] in linked
    ]
    files = {SENTENCES: sentences, LINKS: links, ENGLISH: english}
    for name, rows in files.items():
        write_gzip(directory / name, rows)
    result = Inputs(
        inputs,
        {name: sha256(directory / name) for name in files},
        codes=ctx.registry.codes(NAME),
    )
    save_inputs(directory, result)
    return result


def parse(ctx: Context, inputs: Inputs, stats: Stats) -> Iterator[Record]:
    directory = ctx.cache / NAME
    english = {id: (text, author) for id, _, text, author in _sentences(directory / ENGLISH)}
    links: dict[str, set[str]] = defaultdict(set)
    for sentence, translation in _rows(directory / LINKS):
        links[sentence].add(translation)
    for id, code, text, author in _sentences(directory / SENTENCES):
        lang = ctx.registry.resolve(NAME, code)
        if lang is None:  # possible when the cache predates a new exclusion
            stats.unmatched[code] += 1
            continue
        if not text.strip():
            stats.skipped["no_text"] += 1
            continue
        yield {
            "id": f"{NAME}:{id}",
            "lang": lang,
            "source": NAME,
            "source_lang": code,
            "source_url": SITE + id,
            "license": LICENSE,
            "author": author,
            "text": text,
            "translations": [
                {
                    "lang": "eng",
                    "text": english[other][0],
                    "author": english[other][1],
                    "source_id": other,
                }
                # Links can point to sentences deleted since.
                for other in sorted(links[id] & english.keys(), key=int)
            ],
        }


def _rows(path: Path) -> Iterator[list[str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="\n") as f:
        for line in f:
            yield line.rstrip("\r\n").split("\t")


def _sentences(path: Path) -> Iterator[tuple[str, str, str, str]]:
    for id, code, text, author, *_ in _rows(path):
        yield id, code, text, "" if author == "\\N" else author


def attribution(ctx: Context, records: Iterable[Record]) -> str:
    return """## Tatoeba

Records with `source` set to `tatoeba`. License: \
[CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/).

- Sentences and translations come from [Tatoeba](https://tatoeba.org/). Each is by the \
contributor named in its `author` field; a few have no known author.
- `source_url` links to the sentence. A translation's page is \
`https://tatoeba.org/en/sentences/show/<source_id>`.
"""
