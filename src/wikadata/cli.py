import argparse
import sys
from pathlib import Path

from . import coverage, registry
from .build import Paths, build, context
from .cache import log
from .errors import WikadataError
from .release import package
from .sources import SOURCES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wikadata", description="Build the wikadata dataset.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="project directory")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("registry", help="regenerate data/languages.csv from Glottolog")

    for name, text in (
        ("build", "build the dataset in dist/"),
        ("release", "build the dataset and package it in release/"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--refresh", action="store_true", help="download sources again")
        if name == "build":
            command.add_argument(
                "--source", action="append", default=[], choices=SOURCES,
                help="only this source (repeatable); writes to dist-partial/",
            )  # fmt: skip
            command.add_argument(
                "--lang", action="append", default=[],
                help="only this registry language (repeatable); writes to dist-partial/",
            )  # fmt: skip

    commands.add_parser("coverage", help="regenerate dist/coverage.csv and the README summary")

    args = parser.parse_args(argv)
    paths = Paths(args.root.resolve())
    try:
        if not paths.data.is_dir():
            raise WikadataError(f"{paths.data} not found; run from the project directory")
        if args.command == "registry":
            languages, _ = registry.generate(registry.fetch(paths.cache), paths.data)
            (paths.data / "languages.csv").write_text(registry.to_csv(languages), encoding="utf-8")
            log(f"wrote {len(languages)} languages")
        elif args.command == "build":
            build(paths, args.source, args.lang, args.refresh)
        elif args.command == "release":
            build(paths, refresh=args.refresh)
            package(paths)
        else:
            _coverage(paths)
    except WikadataError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _coverage(paths: Paths) -> None:
    if not (paths.dist / "manifest.json").exists():
        raise WikadataError("there is no full build to report on; run `wikadata build`")
    rows = coverage.compute(context(paths).registry, paths.dist)
    (paths.dist / "coverage.csv").write_text(coverage.to_csv(rows), encoding="utf-8")
    coverage.update_readme(paths.readme, coverage.summary(rows))
    log(f"updated {paths.dist / 'coverage.csv'} and {paths.readme}")
