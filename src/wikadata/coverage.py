"""The coverage report: record counts per registry language and source."""

import csv
import io
import json
from collections import Counter
from pathlib import Path

from .errors import WikadataError
from .registry import Registry
from .schema import KINDS
from .sources import SOURCES

START, END = "<!-- coverage:start -->", "<!-- coverage:end -->"
NOTES = {
    "fil": "No data expected: Wiktionary and Tatoeba put Filipino under Tagalog (tgl)",
}
BUCKETS = ((1000, None), (200, 999), (50, 199), (1, 49), (0, 0))

Row = dict[str, str | int]


def compute(registry: Registry, directory: Path) -> list[Row]:
    """Count records in a built dataset. Languages without data are included."""
    counts: Counter[tuple[str, str]] = Counter()
    translated: Counter[str] = Counter()
    for kind in KINDS:
        for path in (directory / kind).glob("*.jsonl"):
            with path.open(encoding="utf-8") as f:
                for line in f:
                    record = json.loads(line)
                    counts[path.stem, record["source"]] += 1
                    translated[path.stem] += "translations" in record
    rows: list[Row] = []
    for language in registry.languages:
        row: Row = {
            "id": language.id,
            "iso639_3": language.iso639_3,
            "glottocode": language.glottocode,
            "name": language.name,
        }
        for kind in KINDS:
            names = [name for name, source in SOURCES.items() if kind == source.KIND]
            for name in names:
                row[f"{kind}_{name}"] = counts[language.id, name]
            row[f"{kind}_total"] = sum(counts[language.id, name] for name in names)
        row["sentences_translated"] = translated[language.id]
        row["note"] = NOTES.get(language.id, "")
        rows.append(row)
    return rows


def to_csv(rows: list[Row]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def summary(rows: list[Row]) -> str:
    """The Markdown summary for the README."""

    def count(row: Row, column: str) -> int:
        return int(row[column])

    lines = [
        "| Source | Kind | Languages | Records |",
        "| --- | --- | ---: | ---: |",
    ]
    for name, source in SOURCES.items():
        values = [count(row, f"{source.KIND}_{name}") for row in rows]
        lines.append(f"| {name} | {source.KIND} | {sum(map(bool, values))} | {sum(values):,} |")
    words = [count(row, "words_total") for row in rows]
    lines += [
        "",
        f"{sum(map(bool, words))} of {len(rows)} languages have words. Most have few:",
        "",
        "| Words | Languages |",
        "| --- | ---: |",
    ]
    for low, high in BUCKETS:
        label = f"{low:,}+" if high is None else f"{low}-{high}" if high else "none"
        matching = sum(low <= n and (high is None or n <= high) for n in words)
        lines.append(f"| {label} | {matching} |")
    lines += [
        "",
        "Languages with sentences:",
        "",
        "| Language | Sentences | With English translation |",
        "| --- | ---: | ---: |",
    ]
    for row in sorted(rows, key=lambda row: -count(row, "sentences_total")):
        if total := count(row, "sentences_total"):
            translated = count(row, "sentences_translated")
            lines.append(f"| {row['name']} (`{row['id']}`) | {total:,} | {translated:,} |")
    empty = [
        f"{row['name']} (`{row['id']}`)"
        for row in rows
        if not count(row, "words_total") and not count(row, "sentences_total")
    ]
    lines += ["", f"No data yet ({len(empty)}): {', '.join(empty)}."]
    lines += [f"\n`{id}`: {note}." for id, note in NOTES.items()]
    return "\n".join(lines) + "\n"


def update_readme(path: Path, text: str) -> None:
    readme = path.read_text(encoding="utf-8")
    before, start, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise WikadataError(f"{path} has no {START} ... {END} section")
    path.write_text(f"{before}{START}\n\n{text}\n{END}{after}", encoding="utf-8")
