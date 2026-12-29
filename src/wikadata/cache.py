"""Downloads and the per-source input cache."""

import csv
import gzip
import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from .errors import WikadataError

CHUNK = 1 << 20
ATTEMPTS = 10
RETRY_SECONDS = 5.0
# Python's default agent is blocked by some hosts.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; dataset-builder)"}


@dataclass
class Input:
    """One upstream file, as recorded in the manifest."""

    source: str
    url: str
    version: str
    sha256: str
    license: str
    records: int


@dataclass
class Inputs:
    """What `fetch()` leaves behind: upstream files used, and the local files `parse()` reads."""

    inputs: list[Input]
    files: dict[str, str]
    codes: list[str] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    unmatched: dict[str, int] = field(default_factory=dict)


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def get_text(url: str) -> str:
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return str(response.read().decode("utf-8"))
        except (OSError, http.client.HTTPException) as error:
            _check_retry(url, error, attempt)
    raise AssertionError("unreachable")


def download(url: str, dest: Path, refresh: bool = False) -> None:
    """Download to `dest`, resuming an interrupted attempt. Existing files are reused."""
    if dest.exists() and not refresh:
        return
    log(f"downloading {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            _download_once(url, part, _meta_path(part))
            break
        except (OSError, http.client.HTTPException) as error:
            _check_retry(url, error, attempt)
    _meta_path(part).replace(_meta_path(dest))
    part.replace(dest)


def _meta_path(path: Path) -> Path:
    return path.with_name(path.name + ".meta")


def _check_retry(url: str, error: Exception, attempt: int) -> None:
    permanent = isinstance(error, urllib.error.HTTPError) and error.code in {
        400,
        401,
        403,
        404,
        410,
    }
    if permanent or attempt == ATTEMPTS:
        raise WikadataError(f"cannot download {url}: {error}") from error
    log(f"  {error}; retrying")
    time.sleep(RETRY_SECONDS)


def _download_once(url: str, part: Path, meta: Path) -> None:
    headers = dict(HEADERS)
    validator = json.loads(meta.read_text())["validator"] if meta.exists() else ""
    # Without a validator we can't tell whether the server's file is still the same one.
    if part.exists() and part.stat().st_size and validator:
        headers["Range"] = f"bytes={part.stat().st_size}-"
        headers["If-Range"] = validator
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as error:
        if error.code == 416:  # nothing left to send, or the file shrank: start again
            part.unlink()
        raise
    with response:
        resumed = response.status == 206
        etag = response.headers.get("ETag", "")
        modified = response.headers.get("Last-Modified", "")
        strong_etag = "" if etag.startswith("W/") else etag
        if not resumed:
            meta.write_text(
                json.dumps({"validator": strong_etag or modified, "last_modified": modified})
            )
        length = response.headers.get("Content-Length")
        received = 0
        with part.open("ab" if resumed else "wb") as f:
            while chunk := response.read(CHUNK):
                f.write(chunk)
                received += len(chunk)
        if length is not None and received != int(length):
            raise ConnectionError(f"connection closed after {received} of {length} bytes")


def modified_date(path: Path) -> str:
    """The upstream file's modification date, as YYYY-MM-DD."""
    meta = _meta_path(path)
    value = json.loads(meta.read_text())["last_modified"] if meta.exists() else ""
    if not value:
        raise WikadataError(f"no modification date recorded for {path}")
    return parsedate_to_datetime(value).date().isoformat()


def download_pinned(url: str, dest: Path, checksum: str, refresh: bool = False) -> None:
    download(url, dest, refresh)
    if sha256(dest) != checksum:
        raise WikadataError(f"{dest} does not match its pinned checksum; delete it and retry")


def load_inputs(directory: Path) -> Inputs | None:
    """Read back a finished fetch, checking that its files are intact."""
    path = directory / "inputs.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    result = Inputs(**{**data, "inputs": [Input(**i) for i in data["inputs"]]})
    for name, checksum in result.files.items():
        file = directory / name
        if not file.exists() or sha256(file) != checksum:
            raise WikadataError(f"cached file {file} is missing or damaged; run with --refresh")
    return result


def covers(cached: Inputs, codes: Iterable[str], directory: Path) -> bool:
    """Whether cached inputs were filtered with all these codes. If not, they must be filtered
    again, which needs the raw downloads. Inputs restored from a release don't have those."""
    missing = sorted(set(codes) - set(cached.codes))
    if missing and not (directory / "raw").exists():
        raise WikadataError(
            f"the inputs in {directory} were filtered without {', '.join(missing)}; "
            "run with --refresh to download them again"
        )
    return not missing


def save_inputs(directory: Path, result: Inputs) -> None:
    temporary = directory / "inputs.json.tmp"
    temporary.write_text(dump_json(asdict(result)), encoding="utf-8")
    temporary.replace(directory / "inputs.json")


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write_gzip(path: Path, lines: Iterable[bytes]) -> None:
    """Write newline-terminated lines with no timestamp, so equal content gives equal bytes."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw, gzip.GzipFile("", "wb", 6, raw, mtime=0) as f:
        for line in lines:
            f.write(line)
    temporary.replace(path)


def read_csv(path: Path, columns: Iterable[str]) -> Iterator[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = set(columns) - set(reader.fieldnames or ())
        if missing:
            raise WikadataError(f"{path} has no column {', '.join(sorted(missing))}")
        yield from reader


def count_rows(path: Path) -> int:
    return sum(1 for _ in read_csv(path, ()))
