import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from wikadata import cache
from wikadata.errors import WikadataError
from wikadata.schema import SchemaError, normalize, validate
from wikadata.sources import kaikki

BODY = bytes(range(256)) * 40
DOWNLOAD_ONCE = cache._download_once
WORD = {
    "id": "abvd:1",
    "lang": "tgl",
    "source": "abvd",
    "source_lang": "1",
    "source_url": "https://example.org",
    "license": "CC-BY-4.0",
    "word": "kamay",
    "senses": [{"gloss": "hand"}],
}


def check(record: dict[str, Any]) -> None:
    validate(record, {"tgl"}, {"abvd": "CC-BY-4.0"})


def test_normalize_orders_cleans_and_composes() -> None:
    record = normalize(
        {**dict(reversed(WORD.items())), "word": " ba\u0301 ", "loan": False, "ipa": []}
    )
    assert list(record) == list(WORD)
    assert record["word"] == "b\u00e1"
    check(record)


@pytest.mark.parametrize(
    "change",
    [
        {"lang": "xxx"},
        {"license": "MIT"},
        {"id": "kaikki:1"},
        {"word": ""},
        {"word": "ba\u0301"},
        {"senses": []},
        {"senses": [{"tags": ["x"]}]},
        {"pos": "NOPE"},
        {"loan": False},
        {"extra": "x"},
        {"source_url": "ftp://x"},
    ],
)
def test_validate_rejects(change: dict[str, Any]) -> None:
    with pytest.raises(SchemaError):
        check({**WORD, **change})


def test_nested_glosses_are_joined() -> None:
    sense = kaikki._sense({"glosses": ["used for emphasis:", "a noun"], "examples": []})
    assert sense and sense["gloss"] == "used for emphasis: a noun"


def test_table_forms_are_dropped() -> None:
    forms: list[dict[str, Any]] = [
        {"form": "no-table-tags", "tags": ["table-tags"]},
        {"form": "-", "tags": ["plural"]},
        {"form": "{{{5}}}"},
        {"form": "mga", "tags": ["error-unrecognized-form", "plural"]},
    ]
    assert kaikki._forms(forms) == [{"form": "mga", "tags": ["plural"]}]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, list[str | None]]]:
    """A local server that cuts the first response short."""
    monkeypatch.setattr(cache, "_download_once", DOWNLOAD_ONCE)
    monkeypatch.setattr(cache, "RETRY_SECONDS", 0)
    ranges: list[str | None] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/file":
                self.send_error(404)
                return
            requested = self.headers["Range"]
            ranges.append(requested)
            start = int(requested.removeprefix("bytes=").rstrip("-")) if requested else 0
            self.send_response(206 if requested else 200)
            self.send_header("Content-Length", str(len(BODY) - start))
            self.send_header("ETag", '"v1"')
            self.send_header("Last-Modified", "Sat, 26 Dec 2026 06:36:55 GMT")
            self.end_headers()
            self.wfile.write(BODY[start : 1000 if len(ranges) == 1 else None])

        def log_message(self, *_: object) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", ranges
    httpd.shutdown()
    httpd.server_close()


def test_interrupted_download_resumes(server: tuple[str, list[str | None]], tmp_path: Path) -> None:
    url, ranges = server
    path = tmp_path / "file"
    cache.download(f"{url}/file", path)
    assert path.read_bytes() == BODY
    assert ranges == [None, "bytes=1000-"]
    assert cache.modified_date(path) == "2026-12-26"
    cache.download(f"{url}/file", path)
    assert len(ranges) == 2  # reused
    cache.download(f"{url}/file", path, refresh=True)
    assert ranges[2:] == [None]


def test_missing_file_fails_at_once(server: tuple[str, list[str | None]], tmp_path: Path) -> None:
    with pytest.raises(WikadataError, match="404"):
        cache.download(f"{server[0]}/gone", tmp_path / "gone")
