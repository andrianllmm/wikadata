"""The pipeline: fetch, parse, validate, write, report."""

import hashlib
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import coverage, registry
from .cache import dump_json, log
from .errors import WikadataError
from .schema import KINDS, SCHEMA_VERSION, Record, SchemaError, kind, normalize, validate
from .sources import SOURCES, Context, Stats

LICENSE_NOTE = """# Attribution

This dataset combines sources with different licenses. Each record's `license` field gives its \
own. The data was changed from the originals: converted to one JSON format, normalized to Unicode \
NFC, and filtered to languages of the Philippines.

## Glottolog

Language list and names. License: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- Hammarström, H., Forkel, R., Haspelmath, M., & Bank, S. *Glottolog* {version}. Leipzig: Max \
Planck Institute for Evolutionary Anthropology. https://glottolog.org
- CLDF release: [glottolog/glottolog-cldf {version}]\
(https://github.com/glottolog/glottolog-cldf/releases/tag/{version})
"""


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def cache(self) -> Path:
        return self.root / ".cache"

    @property
    def dist(self) -> Path:
        return self.root / "dist"

    @property
    def partial(self) -> Path:
        return self.root / "dist-partial"

    @property
    def release(self) -> Path:
        return self.root / "release"

    @property
    def readme(self) -> Path:
        return self.root / "README.md"


def context(paths: Paths, refresh: bool = False) -> Context:
    glottolog = registry.fetch(paths.cache, refresh)
    return Context(paths.cache, registry.load(glottolog, paths.data), refresh)


def build(
    paths: Paths,
    sources: Collection[str] = (),
    languages: Collection[str] = (),
    refresh: bool = False,
) -> Path:
    """Build the dataset and return its directory. Any filter makes it a partial build."""
    ctx = context(paths, refresh)
    unknown = set(languages) - ctx.registry.ids
    if unknown:
        raise WikadataError(f"not in the registry: {', '.join(sorted(unknown))}")
    glottolog = registry.manifest_input(paths.cache / "glottolog" / "languages.csv")
    inputs = [asdict(glottolog)]
    summaries: dict[str, Any] = {}
    records: list[Record] = []
    for name in SOURCES:
        if sources and name not in sources:
            continue
        kept, source_inputs, summary = _run_source(ctx, name, languages)
        records += kept
        inputs += source_inputs
        summaries[name] = summary
    manifest = {"schema_version": SCHEMA_VERSION, "inputs": inputs, "sources": summaries}

    target = paths.partial if sources or languages else paths.dist
    with swap(target) as directory:
        _write_records(directory, records)
        (directory / "manifest.json").write_text(dump_json(manifest), encoding="utf-8")
        (directory / "ATTRIBUTION.md").write_text(attribution(ctx, records), encoding="utf-8")
        rows = coverage.compute(ctx.registry, directory)
        (directory / "coverage.csv").write_text(coverage.to_csv(rows), encoding="utf-8")
    log(f"wrote {len(records)} records to {target}")
    return target


def _run_source(
    ctx: Context, name: str, languages: Collection[str]
) -> tuple[list[Record], list[dict[str, Any]], dict[str, Any]]:
    source = SOURCES[name]
    inputs = source.fetch(ctx)
    log(f"parsing {name}")
    stats = Stats(Counter(inputs.skipped), Counter(inputs.unmatched))
    licenses = {name: source.LICENSE}
    seen: dict[str, Record] = {}
    duplicates = 0
    for raw in source.parse(ctx, inputs, stats):
        try:
            record = normalize(raw)
            if "id" not in record:
                record = {"id": f"{name}:{_content_hash(record)}", **record}
            validate(record, ctx.registry.ids, licenses)
        except SchemaError as error:
            shown = json.dumps(raw, ensure_ascii=False)[:500]
            raise WikadataError(f"invalid {name} record: {error}\n{shown}") from error
        if kind(record) != source.KIND:
            raise WikadataError(f"{name} gave a record that is not in {source.KIND}")
        previous = seen.setdefault(record["id"], record)
        if previous is not record:
            if previous != record:
                raise WikadataError(f"two different records have the id {record['id']}")
            duplicates += 1
    if not seen:
        raise WikadataError(f"{name} gave no records; its format may have changed")
    kept = [r for r in seen.values() if not languages or r["lang"] in languages]
    summary = {
        source.KIND: len(kept),
        "duplicates_dropped": duplicates,
        "skipped": dict(sorted(stats.skipped.items())),
        "unmatched_languages": dict(sorted(stats.unmatched.items())),
    }
    return kept, [asdict(i) for i in inputs.inputs], summary


def _content_hash(record: Record) -> str:
    return hashlib.sha256(to_line(record)).hexdigest()[:20]


def to_line(record: Record) -> bytes:
    text = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8") + b"\n"


def _write_records(directory: Path, records: Iterable[Record]) -> None:
    groups: dict[tuple[str, str], list[Record]] = defaultdict(list)
    for record in records:
        groups[kind(record), record["lang"]].append(record)
    for name in KINDS:
        (directory / name).mkdir()
    for (name, lang), group in sorted(groups.items()):
        with (directory / name / f"{lang}.jsonl").open("wb") as f:
            f.writelines(to_line(r) for r in sorted(group, key=lambda r: str(r["id"])))


def read_records(directory: Path) -> Iterator[Record]:
    for name in KINDS:
        for path in sorted((directory / name).glob("*.jsonl")):
            with path.open(encoding="utf-8") as f:
                yield from map(json.loads, f)


def attribution(ctx: Context, records: Collection[Record]) -> str:
    sections = [LICENSE_NOTE.format(version=registry.VERSION)]
    for name, source in SOURCES.items():
        own = [record for record in records if record["source"] == name]
        if own:
            sections.append(source.attribution(ctx, own))
    return "\n".join(sections)


class swap:
    """A temporary directory that replaces `target` only if the block succeeds."""

    def __init__(self, target: Path) -> None:
        self.target = target

    def __enter__(self) -> Path:
        parent = self.target.parent
        self.temporary = Path(tempfile.mkdtemp(prefix=f".{self.target.name}-", dir=parent))
        self.temporary.chmod(0o755)
        return self.temporary

    def __exit__(self, error: type[BaseException] | None, *_: object) -> None:
        if error:
            shutil.rmtree(self.temporary)
            return
        old = self.temporary.with_name(self.temporary.name + "-old")
        with suppress(FileNotFoundError):
            self.target.rename(old)
        self.temporary.rename(self.target)
        shutil.rmtree(old, ignore_errors=True)
