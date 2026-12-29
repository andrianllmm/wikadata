import bz2
import gzip
import json
import shutil
from pathlib import Path

import pytest

from wikadata import cache, registry
from wikadata.build import Paths
from wikadata.sources import abvd

SAMPLES = Path(__file__).parent / "samples"
MODIFIED = json.dumps({"validator": "", "last_modified": "Sat, 26 Dec 2026 06:36:55 GMT"})


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(url: str, *_: object) -> None:
        raise AssertionError(f"tests must not download {url}")

    monkeypatch.setattr(cache, "_download_once", refuse)
    monkeypatch.setattr(cache, "get_text", refuse)


@pytest.fixture
def paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """A project whose downloads are already in the cache, filled from the samples."""
    paths = Paths(tmp_path)
    fill_cache(paths.cache)
    checksums = {name: cache.sha256(SAMPLES / "abvd" / name) for name in abvd.CHECKSUMS}
    glottolog = SAMPLES / "glottolog" / "languages.csv"
    monkeypatch.setattr(abvd, "CHECKSUMS", checksums)
    monkeypatch.setattr(registry, "SHA256", cache.sha256(glottolog))

    paths.data.mkdir()
    (paths.data / "exclude.csv").write_text("id,reason\nind,Indonesia\nase,United States\n")
    (paths.data / "aliases.csv").write_text("source,source_code,id\nkaikki,tl,tgl\n")
    languages, _ = registry.generate(glottolog, paths.data)
    (paths.data / "languages.csv").write_text(registry.to_csv(languages), encoding="utf-8")
    paths.readme.write_text("# Title\n\n<!-- coverage:start -->\n<!-- coverage:end -->\n\nEnd\n")
    return paths


def fill_cache(directory: Path) -> None:
    shutil.copytree(SAMPLES / "glottolog", directory / "glottolog")
    shutil.copytree(SAMPLES / "abvd", directory / "abvd")
    kaikki = directory / "kaikki" / "raw"
    kaikki.mkdir(parents=True)
    dump = (SAMPLES / "kaikki" / "raw-wiktextract-data.jsonl").read_bytes()
    (kaikki / "raw-wiktextract-data.jsonl.gz").write_bytes(gzip.compress(dump, mtime=0))
    (kaikki / "dump-date.txt").write_text("2026-10-01\n")
    tatoeba = directory / "tatoeba" / "raw"
    tatoeba.mkdir(parents=True)
    shutil.copy(SAMPLES / "tatoeba" / "index.html", tatoeba)
    for path in (SAMPLES / "tatoeba").glob("*.tsv"):
        (tatoeba / f"{path.name}.bz2").write_bytes(bz2.compress(path.read_bytes()))
        (tatoeba / f"{path.name}.bz2.meta").write_text(MODIFIED)
