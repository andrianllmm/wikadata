import csv

import pytest

from wikadata import registry
from wikadata.build import Paths, context
from wikadata.cli import main
from wikadata.errors import WikadataError

from .conftest import SAMPLES


def load(paths: Paths) -> registry.Registry:
    return registry.load(SAMPLES / "glottolog" / "languages.csv", paths.data)


def test_committed_registry() -> None:
    with (SAMPLES.parents[1] / "data" / "languages.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    ids = {row["id"] for row in rows}
    assert len(rows) == len(ids) == 172
    assert sum(bool(row["iso639_3"]) for row in rows) == 170
    assert {"ill", "fil", "tgl", "cbk", "esy", "psp", "tsg", "sxn"} <= ids
    assert not {"ind", "ase", "kgh", "mst", "myt", "ays", "ayy", "dyg"} & ids


def test_inclusion_rule(paths: Paths) -> None:
    ids = load(paths).ids
    assert "ill" in ids  # listed only through its Philippine dialect
    assert {"taut1234", "mala1534"} <= ids  # no ISO code
    assert not {"kgh", "ays", "ind", "ase", "ban"} & ids


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (("tgl",), "tgl"),
        (("taga1270",), "tgl"),
        (("ubl",), "bhk"),
        (("ebk",), "bkb"),
        (("ilp",), "ill"),
        (("babu1242", "ivv"), "ivb"),
        (("", "ivv"), "ivv"),
        (("tl",), "tgl"),
        (("en",), None),
        (("",), None),
    ],
)
def test_resolve(paths: Paths, codes: tuple[str, ...], expected: str | None) -> None:
    assert load(paths).resolve("kaikki", *codes) == expected


def test_aliases_belong_to_one_source(paths: Paths) -> None:
    assert load(paths).resolve("tatoeba", "tl") is None


def test_unknown_alias_and_exclusion_fail(paths: Paths) -> None:
    (paths.data / "aliases.csv").write_text("source,source_code,id\nkaikki,tl,nope\n")
    with pytest.raises(WikadataError, match="nope"):
        load(paths)
    with (paths.data / "exclude.csv").open("a") as f:
        f.write("typo,x\n")
    with pytest.raises(WikadataError, match="typo"):
        load(paths)


def test_outdated_registry_fails_until_regenerated(paths: Paths) -> None:
    with (paths.data / "exclude.csv").open("a") as f:
        f.write("yka,test\n")
    with pytest.raises(WikadataError, match="out of date"):
        context(paths)
    assert main(["--root", str(paths.root), "registry"]) == 0
    assert "yka" not in context(paths).registry.ids
