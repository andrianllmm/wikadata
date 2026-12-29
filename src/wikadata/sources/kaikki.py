"""Kaikki: dictionary entries extracted from English Wiktionary."""

import gzip
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..cache import (
    Input,
    Inputs,
    covers,
    download,
    get_text,
    load_inputs,
    log,
    save_inputs,
    sha256,
    write_gzip,
)  # fmt: skip
from ..errors import WikadataError
from ..schema import Record
from .base import Context, Stats

NAME = "kaikki"
LICENSE = "CC-BY-SA-4.0"
KIND = "words"
ARCHIVE = "wiktionary-cc-by-sa"

DUMP = "raw-wiktextract-data.jsonl.gz"
URL = f"https://kaikki.org/dictionary/{DUMP}"
PAGE = "https://kaikki.org/dictionary/rawdata.html"
ENTRIES = "entries.jsonl.gz"

# Only what parse() reads is kept in the filtered file.
ENTRY_KEYS = (
    "word", "lang", "lang_code", "pos", "etymology_text", "forms", "synonyms", "antonyms",
)  # fmt: skip
SENSE_KEYS = (
    "glosses", "tags", "raw_tags", "topics", "form_of", "alt_of", "synonyms", "antonyms",
)  # fmt: skip

# conj is left out: Wiktionary doesn't say whether it is coordinating or subordinating.
POS = {
    "adj": "ADJ",
    "adv": "ADV",
    "article": "DET",
    "det": "DET",
    "intj": "INTJ",
    "name": "PROPN",
    "noun": "NOUN",
    "num": "NUM",
    "particle": "PART",
    "postp": "ADP",
    "prep": "ADP",
    "pron": "PRON",
    "punct": "PUNCT",
    "symbol": "SYM",
    "verb": "VERB",
}

# Tags on pseudo-forms that describe the inflection table instead of giving a form.
TABLE_TAGS = {"table-tags", "inflection-template"}
PARSER_TAGS = {"error-unrecognized-form", "error-unknown-tag"}

# A line's closing brace ends the entry itself, so a lang_code just before it is the entry's own.
# This avoids decoding most lines; the others are decoded in full.
LAST_LANG_CODE = re.compile(rb'"lang_code": "([^"\\]+)"\}\s*$')


def fetch(ctx: Context) -> Inputs:
    directory = ctx.cache / NAME
    if not ctx.refresh and (cached := load_inputs(directory)):
        codes = ctx.registry.codes(NAME)
        if covers(cached, codes, directory):
            return cached
    (directory / "inputs.json").unlink(missing_ok=True)
    raw = directory / "raw" / DUMP
    version = _download_dump(raw, ctx.refresh)
    log("filtering the Kaikki dump")
    counts: Counter[str] = Counter()
    write_gzip(directory / ENTRIES, _filter(raw, ctx, counts))
    redirects = counts.pop("", 0)
    unmatched = {
        code: count
        for code, count in sorted(counts.items())
        if ctx.registry.resolve(NAME, code) is None
    }
    result = Inputs(
        [Input(NAME, URL, version, sha256(raw), LICENSE, counts.total() + redirects)],
        {ENTRIES: sha256(directory / ENTRIES)},
        codes=ctx.registry.codes(NAME),
        skipped={"redirect": redirects},
        unmatched=unmatched,
    )
    save_inputs(directory, result)
    return result


def _download_dump(raw: Path, refresh: bool) -> str:
    """Download the dump and return the date of the Wiktionary dump it was made from."""
    date_file = raw.with_name("dump-date.txt")
    if raw.exists() and date_file.exists() and not refresh:
        return date_file.read_text().strip()
    before = _dump_date()
    download(URL, raw, refresh)
    if _dump_date() != before:
        raw.unlink()
        raise WikadataError("Kaikki published a new dump during the download; run again")
    date_file.write_text(before + "\n")
    return before


def _dump_date() -> str:
    match = re.search(r"enwiktionary\s+dump\s+dated\s+(\d{4}-\d{2}-\d{2})", get_text(PAGE))
    if not match:
        raise WikadataError(f"{PAGE} no longer states the Wiktionary dump date")
    return match[1]


def _filter(raw: Path, ctx: Context, counts: Counter[str]) -> Iterator[bytes]:
    """Yield trimmed registry-language entries, counting every line by language code."""
    wanted: dict[str, bool] = {}
    with gzip.open(raw, "rb") as lines:
        for line in lines:
            match = LAST_LANG_CODE.search(line)
            entry: dict[str, Any] = {} if match else json.loads(line)
            code = match[1].decode() if match else entry.get("lang_code", "")
            if not code and "redirect" not in entry:
                raise WikadataError(f"Kaikki entry without lang_code: {line[:200]!r}")
            counts[code] += 1
            if code not in wanted:
                wanted[code] = bool(code) and ctx.registry.resolve(NAME, code) is not None
            if wanted[code]:
                entry = _trim(entry or json.loads(line))
                yield json.dumps(entry, ensure_ascii=False).encode() + b"\n"


def _trim(entry: dict[str, Any]) -> dict[str, Any]:
    """Keep the fields parse() uses. Quotations are dropped: they can be under copyright."""
    result = {key: entry[key] for key in ENTRY_KEYS if key in entry}
    result["sounds"] = [{"ipa": s["ipa"]} for s in entry.get("sounds", ()) if "ipa" in s]
    result["senses"] = []
    for sense in entry["senses"]:
        kept = {key: sense[key] for key in SENSE_KEYS if key in sense}
        kept["examples"] = [
            {key: e[key] for key in ("text", "translation") if key in e}
            for e in sense.get("examples", ())
            if e.get("type") == "example" and "ref" not in e
        ]
        result["senses"].append(kept)
    return result


def parse(ctx: Context, inputs: Inputs, stats: Stats) -> Iterator[Record]:
    with gzip.open(ctx.cache / NAME / ENTRIES, "rt", encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            missing = {"word", "lang", "lang_code", "pos"} - entry.keys()
            if missing:
                raise WikadataError(f"Kaikki entry has no {', '.join(sorted(missing))}: {line}")
            lang = ctx.registry.resolve(NAME, entry["lang_code"])
            if lang is None:  # possible when the cache predates a new exclusion
                stats.unmatched[entry["lang_code"]] += 1
                continue
            senses = [s for sense in entry["senses"] if (s := _sense(sense))]
            if not entry["word"].strip():
                stats.skipped["no_word"] += 1
                continue
            if not senses:
                stats.skipped["no_gloss"] += 1
                continue
            if len(senses) == 1:  # with several senses, entry-level links can't be placed
                for key in ("synonyms", "antonyms"):
                    senses[0][key] = _unique(senses[0][key] + _words(entry.get(key, ())))
            yield {
                "lang": lang,
                "source": NAME,
                "source_lang": entry["lang_code"],
                "source_url": _url(entry["word"], entry["lang"]),
                "license": LICENSE,
                "word": entry["word"],
                "pos": POS.get(entry["pos"], ""),
                "pos_raw": entry["pos"],
                "senses": senses,
                "ipa": _unique(sound["ipa"] for sound in entry["sounds"]),
                "forms": _forms(entry.get("forms", ())),
                "etymology": _etymology(entry),
            }


def _url(word: str, language: str) -> str:
    title = quote(word.replace(" ", "_"), safe="")
    return f"https://en.wiktionary.org/wiki/{title}#{quote(language.replace(' ', '_'))}"


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _words(links: Iterable[dict[str, Any]]) -> list[str]:
    return _unique(link.get("word", "") for link in links)


def _sense(sense: dict[str, Any]) -> dict[str, Any] | None:
    # Nested definitions come as [parent, child]; the child often makes no sense alone.
    glosses = [" ".join(gloss.split()).rstrip(":") for gloss in sense.get("glosses", ())]
    gloss = ": ".join(gloss for gloss in glosses if gloss)
    if not gloss:
        return None
    return {
        "gloss": gloss,
        "tags": _unique(
            tag for key in ("tags", "raw_tags", "topics") for tag in sense.get(key, ())
        ),
        "form_of": _words([*sense.get("form_of", ()), *sense.get("alt_of", ())]),
        "examples": [_example(example) for example in sense["examples"] if example.get("text")],
        "synonyms": _words(sense.get("synonyms", ())),
        "antonyms": _words(sense.get("antonyms", ())),
    }


def _example(example: dict[str, str]) -> dict[str, str]:
    translation = example.get("translation", "")
    if translation.startswith("(please add an English translation"):
        translation = ""
    return {"text": example["text"], "translation": translation}


def _forms(forms: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for form in forms:
        tags = form.get("tags", [])
        text = form["form"].strip()
        # "{{{" is a template parameter Wiktionary left unfilled.
        if TABLE_TAGS.intersection(tags) or text in ("", "-", "–", "—") or "{{{" in text:
            continue
        item = {"form": form["form"], "tags": [tag for tag in tags if tag not in PARSER_TAGS]}
        if item not in result:
            result.append(item)
    return result


def _etymology(entry: dict[str, Any]) -> str:
    """Drop the flattened etymology tree some entries start with. Its last line is the entry."""
    text: str = entry.get("etymology_text", "")
    lines = text.split("\n")
    if lines[0].strip() != "Etymology tree":
        return text
    root = _plain(f"{entry['lang']} {entry['word']}")
    ends = [i for i, line in enumerate(lines) if _plain(line) == root]
    return "\n".join(lines[ends[-1] + 1 :]) if ends else ""


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


def attribution(ctx: Context, records: Iterable[Record]) -> str:
    inputs = load_inputs(ctx.cache / NAME)
    assert inputs
    return f"""## Wiktionary, through Kaikki and Wiktextract

Records with `source` set to `kaikki`. License: \
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Anything you share that adapts \
these records must use the same or a compatible license.

- Written by the contributors to [English Wiktionary](https://en.wiktionary.org/). Each record's \
`source_url` links to its entry, whose history page lists the authors.
- Wiktionary also offers its text under the \
[GFDL](https://www.gnu.org/licenses/fdl-1.3.html). This dataset uses it under CC BY-SA 4.0.
- Extracted by [Kaikki]({PAGE}) from the Wiktionary dump of {inputs.inputs[0].version}.
- Ylonen, T. (2022). Wiktextract: Wiktionary as Machine-Readable Structured Data. *Proceedings \
of the 13th Conference on Language Resources and Evaluation (LREC)*, pp. 1317-1325.
"""
