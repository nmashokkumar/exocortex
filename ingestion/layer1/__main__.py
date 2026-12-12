"""Explicit inputs only. A new directory is required unless --resume is used."""
import argparse
import os
from pathlib import Path
import sys

from .runner import PILOT, run


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", type=Path, default=Path("samples"))
    ap.add_argument("--provider", choices=PILOT)
    ap.add_argument("--input", type=Path, nargs="+")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--batch-size", type=int, default=0,
                    help="Checkpoint and reclaim memory every N records (0 = single pass).")
    ap.add_argument("--resume", action="store_true",
                    help="Resume an interrupted run from checkpoint.json and retry failed records.")
    ap.add_argument("--max-retries", type=int, default=2,
                    help="Maximum retries per record before recording failure and continuing.")
    a = ap.parse_args()
    if bool(a.provider) != bool(a.input) or not (a.out or a.dry_run):
        ap.error("Use --provider with --input. Supply --out unless dry-running.")
    if a.resume and a.dry_run:
        ap.error("--resume cannot be combined with --dry-run.")
    os.umask(0o077)
    try:
        run(
            a.out,
            a.samples,
            a.provider,
            a.input,
            a.dry_run,
            batch_size=a.batch_size,
            resume=a.resume,
            max_retries=a.max_retries,
        )
    except (OSError, ValueError, TypeError, IndexError, KeyError, RecursionError, RuntimeError) as exc:
        # Native parsing errors may include untrusted source text.
        sys.exit(f"Stopped ({type(exc).__name__}). Check input and use --resume or a fresh output directory.")


if __name__ == "__main__":
    main()
