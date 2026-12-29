"""Release archives: the dataset split by license, and the filtered inputs it was built from."""

import gzip
import io
import tarfile
from pathlib import Path

from .build import Paths, attribution, context, read_records, swap, to_line
from .cache import log, sha256
from .errors import WikadataError
from .sources import SOURCES

# Glottolog and ABVD stay downloadable at their tags; the others replace their files.
ARCHIVED_INPUTS = ("kaikki", "tatoeba")


def package(paths: Paths) -> Path:
    """Archive a full build in `release/`."""
    if not (paths.dist / "manifest.json").exists():
        raise WikadataError("there is no full build to package; run `wikadata build`")
    ctx = context(paths)
    records = list(read_records(paths.dist))
    with swap(paths.release) as directory:
        for archive in sorted({source.ARCHIVE for source in SOURCES.values()}):
            names = {name for name, source in SOURCES.items() if archive == source.ARCHIVE}
            own = [record for record in records if record["source"] in names]
            files: dict[str, bytes] = {
                name: (paths.dist / name).read_bytes() for name in ("coverage.csv", "manifest.json")
            }
            files["ATTRIBUTION.md"] = attribution(ctx, own).encode()
            contents: dict[str, list[bytes]] = {}
            for record in own:
                kind = SOURCES[record["source"]].KIND
                contents.setdefault(f"{kind}/{record['lang']}.jsonl", []).append(to_line(record))
            files |= {name: b"".join(lines) for name, lines in contents.items()}
            _write_archive(directory, f"wikadata-{archive}", files)
        for name in ARCHIVED_INPUTS:
            files = {
                f"{name}/{path.name}": path.read_bytes()
                for path in (paths.cache / name).iterdir()
                if path.is_file()
            }
            own = [record for record in records if record["source"] == name]
            files[f"{name}/ATTRIBUTION.md"] = attribution(ctx, own).encode()
            _write_archive(directory, f"wikadata-inputs-{name}", files, prefix="")
        archives = sorted(directory.glob("*.tar.gz"))
        sums = "".join(f"{sha256(path)}  {path.name}\n" for path in archives)
        (directory / "SHA256SUMS").write_text(sums)
    log(f"wrote release archives to {paths.release}")
    return paths.release


def _write_archive(
    directory: Path, name: str, files: dict[str, bytes], prefix: str | None = None
) -> None:
    """Write a .tar.gz with fixed metadata, so equal contents give equal bytes."""
    prefix = f"{name}/" if prefix is None else prefix
    with (
        (directory / f"{name}.tar.gz").open("wb") as raw,
        gzip.GzipFile("", "wb", 9, raw, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for path, content in sorted(files.items()):
            info = tarfile.TarInfo(prefix + path)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
