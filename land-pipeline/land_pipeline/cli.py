"""CLI entry: python -m land_pipeline --stage ..."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from land_pipeline.config import PipelineConfig, load_config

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


def config_from_args(args: argparse.Namespace) -> PipelineConfig:
    cfg = load_config(Path(args.config))
    if args.years:
        start, _, end = args.years.partition(":")
        cfg = replace(cfg, years=tuple(range(int(start), int(end) + 1)))
    if args.out:
        cfg = replace(cfg, out_dir=Path(args.out))
    if args.keep_full_res:
        cfg = replace(cfg, keep_full_res=True)
    return cfg


def main(argv: list[str] | None = None) -> int:
    # argparse exits 2 on an unknown --stage (choices enforcement) and 0 on --help.
    args = build_parser().parse_args(argv)
    cfg = config_from_args(args)

    if args.stage in ("discover", "all"):
        from land_pipeline.discover import run_discover

        out = run_discover(cfg)
        print(f"discover: wrote {out}")

    if args.stage in ("select", "all"):
        from land_pipeline.select import run_select

        out = run_select(cfg)
        print(f"select: wrote {out}")

    if args.stage in ("accumulate", "all"):
        from land_pipeline.accumulate import run_accumulate

        out = run_accumulate(cfg)
        print(f"accumulate: wrote {out}")

    if args.stage in ("zonal", "all"):
        from land_pipeline.zonal import run_zonal

        out = run_zonal(cfg)
        print(f"zonal: wrote {out}")

    if args.stage in ("frames", "all"):
        from land_pipeline.frames import run_frames

        paths = run_frames(cfg)
        print(f"frames: wrote {len(paths)} frames")

    # Stage package is wired by Task 7.
    wired = ("discover", "select", "accumulate", "zonal", "frames")
    remaining = [s for s in STAGES if s not in (*wired, "all")]
    if args.stage not in (*wired, "all"):
        print(f"stage={args.stage} not yet wired (wired so far: "
              f"{', '.join(wired)})")
    elif args.stage == "all":
        print(f"all: {', '.join(wired)} done; remaining stages not yet wired "
              f"({', '.join(remaining)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
