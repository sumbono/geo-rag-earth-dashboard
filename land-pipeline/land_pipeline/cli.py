"""CLI entry: python -m land_pipeline --stage ..."""

from __future__ import annotations

import argparse
import sys

STAGES = ("discover", "select", "accumulate", "zonal", "frames", "package", "all")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="land_pipeline",
        description="Offline KSA land-surface-temperature pipeline (2002-2026).",
    )
    parser.add_argument(
        "--stage",
        required=True,
        choices=STAGES,
        help="pipeline stage to run (or 'all' in order)",
    )
    parser.add_argument("--config", default="config/ksa-default.json",
                        help="path to JSON config (default: config/ksa-default.json)")
    parser.add_argument("--years", default=None, metavar="A:B",
                        help="override year range, e.g. 2002:2026")
    parser.add_argument("--out", default=None, metavar="DIR",
                        help="override out_dir")
    parser.add_argument("--keep-full-res", action="store_true",
                        help="persist full-resolution COGs under out/ (opt-in, D7)")
    return parser


def main(argv: list[str] | None = None) -> int:
    # argparse exits 2 on an unknown --stage (choices enforcement) and 0 on --help.
    args = build_parser().parse_args(argv)
    # Stage dispatch is wired by Tasks 2-7; Task 1 only proves the contract.
    print(f"stage={args.stage} config={args.config} (dispatch not yet wired)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
