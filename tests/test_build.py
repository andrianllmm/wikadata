import gzip
import json
import shutil
import tarfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from wikadata import cache
from wikadata.build import Paths, build, read_records
from wikadata.cli import main
from wikadata.errors import WikadataError
from wikadata.release import package
from wikadata.sources import abvd, kaikki


def files(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


def find(directory: Path, **fields: str) -> dict[str, Any]:
    matches = [r for r in read_records(directory) if fields.items() <= r.items()]
    assert len(matches) == 1, matches
    return matches[0]


def test_same_inputs_give_same_bytes(paths: Paths) -> None:
    first = files(build(paths))
    for source in ("abvd", "kaikki", "tatoeba"):
        (paths.cache / source / "inputs.json").unlink()  # filter again, too
    assert files(build(paths)) == first
    assert {"coverage.csv", "manifest.json", "ATTRIBUTION.md", "words/tgl.jsonl"} <= first.keys()


def test_records_are_sorted_by_id(paths: Paths) -> None:
    for path in build(paths).glob("*/*.jsonl"):
        ids = [json.loads(line)["id"] for line in path.read_text().splitlines()]
        assert ids == sorted(set(ids))


def test_abvd(paths: Paths) -> None:
    dist = build(paths)
    records = [r for r in read_records(dist) if r["source"] == "abvd"]
    babuyan = [r for r in records if r["source_lang"] == "289"]
    assert babuyan and {r["lang"] for r in babuyan} == {"ivb"}
    loan = next(r for r in records if "loan" in r)
    assert loan["loan"] is True and loan["citation"] == "334"
    assert list(loan)[:6] == ["id", "lang", "source", "source_lang", "source_url", "license"]
    summary = json.loads((dist / "manifest.json").read_text())["sources"]["abvd"]
    assert summary["unmatched_languages"] == {"ban": 5}
    assert "Reid, Lawrence" in (dist / "ATTRIBUTION.md").read_text()


def test_kaikki(paths: Paths) -> None:
    dist = build(paths)
    summary = json.loads((dist / "manifest.json").read_text())["sources"]["kaikki"]
    assert summary["duplicates_dropped"] == 1
    assert summary["skipped"] == {"no_gloss": 1, "redirect": 1}
    assert summary["unmatched_languages"] == {"en": 1}  # despite its Tagalog translation

    debate = find(dist, source="kaikki", word="debate")
    assert (debate["lang"], debate["source_lang"], debate["pos"]) == ("tgl", "tl", "NOUN")
    assert debate["source_url"] == "https://en.wiktionary.org/wiki/debate#Tagalog"
    assert debate["etymology"] == "Borrowed from Spanish debate."
    assert find(dist, source="kaikki", word="amigo")["lang"] == "bhk"
    assert "pos" not in find(dist, source="kaikki", word="a-")
    assert any("form_of" in s for s in find(dist, source="kaikki", word="hi")["senses"])


def test_quotations_never_leave_the_raw_dump(paths: Paths) -> None:
    dist = build(paths)
    entries = gzip.decompress((paths.cache / "kaikki" / kaikki.ENTRIES).read_bytes())
    assert find(dist, source="kaikki", word="abnormal")["lang"] == "ceb"  # sample has QUOTED text
    for content in [entries, *files(dist).values()]:
        assert b"QUOTED" not in content


def test_tatoeba(paths: Paths) -> None:
    dist = build(paths)
    record = find(dist, id="tatoeba:508366")
    assert record["license"] == "LicenseRef-CC-BY-2.0-FR"
    assert record["translations"] == [
        {"lang": "eng", "text": "Can I help you?", "author": "CK", "source_id": "25095"},
        {"lang": "eng", "text": "May I help you?", "author": "lukaszpp", "source_id": "456357"},
    ]
    assert "translations" not in find(dist, id="tatoeba:433280")  # its link is dead
    assert "author" not in find(dist, id="tatoeba:12574612")
    assert "author" not in find(dist, id="tatoeba:4629658")["translations"][0]


def test_coverage(paths: Paths) -> None:
    build(paths)
    assert main(["--root", str(paths.root), "coverage"]) == 0
    rows = (paths.dist / "coverage.csv").read_text().splitlines()
    assert len(rows) == 1 + len((paths.data / "languages.csv").read_text().splitlines()) - 1
    assert next(row for row in rows if row.startswith("fil,")).endswith("Tagalog (tgl)")
    readme = paths.readme.read_text()
    assert "| tatoeba | sentences | 2 | 9 |" in readme
    assert readme.startswith("# Title") and readme.endswith("End\n")


def test_partial_builds_stay_apart(paths: Paths) -> None:
    target = build(paths, sources=["tatoeba"], languages=["ilo"])
    assert target == paths.partial and not paths.dist.exists()
    assert {(r["source"], r["lang"]) for r in read_records(target)} == {("tatoeba", "ilo")}
    with pytest.raises(WikadataError, match="nope"):
        build(paths, languages=["nope"])


def test_failure_keeps_the_previous_build(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    before = files(build(paths))

    def bad(*_: object) -> Iterator[dict[str, Any]]:
        yield {"id": "abvd:1", "lang": "xxx", "source": "abvd", "word": "a", "senses": []}

    monkeypatch.setattr(abvd, "parse", bad)
    with pytest.raises(WikadataError, match="invalid abvd record"):
        build(paths)
    assert files(paths.dist) == before
    assert not list(paths.root.glob(".dist*"))


def test_source_without_records_fails(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abvd, "parse", lambda *_: iter(()))
    with pytest.raises(WikadataError, match="no records"):
        build(paths)


def test_changed_columns_fail(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    forms = paths.cache / "abvd" / "forms.csv"
    forms.write_text(forms.read_text().replace("Loan,", "Borrowed,", 1))
    monkeypatch.setitem(abvd.CHECKSUMS, "forms.csv", cache.sha256(forms))
    with pytest.raises(WikadataError, match="no column Loan"):
        build(paths)


def test_damaged_cache_fails(paths: Paths) -> None:
    build(paths)
    (paths.cache / "tatoeba" / "links.tsv.gz").write_bytes(b"")
    with pytest.raises(WikadataError, match="--refresh"):
        build(paths)


def test_new_alias_filters_the_raw_files_again(paths: Paths) -> None:
    build(paths)
    with (paths.data / "aliases.csv").open("a") as f:
        f.write("kaikki,en,tgl\n")
    assert find(build(paths), source="kaikki", word="hand")["source_lang"] == "en"

    shutil.rmtree(paths.cache / "kaikki" / "raw")  # as when restored from a release
    with (paths.data / "aliases.csv").open("a") as f:
        f.write("kaikki,fr,tgl\n")
    with pytest.raises(WikadataError, match="without fr"):
        build(paths)


def test_release_splits_licenses_and_can_be_rebuilt(paths: Paths, tmp_path: Path) -> None:
    dist = files(build(paths))
    release = package(paths)
    first = files(release)
    assert files(package(paths)) == first

    def records(archive: str) -> list[dict[str, Any]]:
        with tarfile.open(release / f"{archive}.tar.gz") as tar:
            members = [m for m in tar.getmembers() if m.name.endswith(".jsonl")]
            contents = [tar.extractfile(m) for m in members]
            return [json.loads(line) for f in contents if f for line in f]

    open_records = records("wikadata-cc-by")
    share_alike = records("wikadata-wiktionary-cc-by-sa")
    assert {r["source"] for r in open_records} == {"abvd", "tatoeba"}
    assert {r["license"] for r in share_alike} == {"CC-BY-SA-4.0"}
    assert len(open_records) + len(share_alike) == len(list(read_records(paths.dist)))

    for name in ("kaikki", "tatoeba"):
        directory = paths.cache / name
        directory.rename(tmp_path / f"old-{name}")
        with tarfile.open(release / f"wikadata-inputs-{name}.tar.gz") as tar:
            tar.extractall(paths.cache, filter="data")
        assert not (directory / "raw").exists()
    assert files(build(paths)) == dist
