"""Checkpointed, memory-bounded batch runner for Layer 1 with atomic writes and retry."""
from __future__ import annotations

import gc
import hashlib
import json
import os
from pathlib import Path
import resource
import sys
from time import perf_counter_ns
from typing import Any

from .adapters import ingest
from .engine import clean

PILOT = {"chatgpt": [2, 5, 1], "gemini": [3, 4, 8], "claude": [3, 4, 8]}


def atomic_write_json(path: Path, obj: Any) -> None:
    """Write JSON atomically via temp file + fsync + replace."""
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid_pair(out_dir: Path, ordinal: int) -> bool:
    """Verify both cleaned record and audit exist and parse as valid JSON."""
    rec = out_dir / f"{ordinal:06d}.json"
    aud = out_dir / f"{ordinal:06d}.audit.json"
    if not rec.is_file() or not aud.is_file():
        return False
    try:
        json.loads(rec.read_bytes())
        json.loads(aud.read_bytes())
        return True
    except (OSError, ValueError):
        return False


def _clean_with_retries(row: dict[str, Any], max_retries: int) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Run clean(row) with bounded retries on unexpected errors."""
    last_exc: Exception | None = None
    attempts = 0
    for attempt in range(max_retries + 1):
        attempts = attempt + 1
        try:
            cleaned, audit = clean(row)
            return cleaned, audit, attempts
        except (ValueError, TypeError, KeyError, IndexError, RecursionError, MemoryError) as exc:
            last_exc = exc
    assert last_exc is not None
    raise last_exc


def _normalize_sources(
    provider: str | None,
    samples: Path,
    source: Path | list[Path] | tuple[Path, ...] | None,
) -> list[tuple[str, Path, list[int] | None]]:
    if provider:
        if source is None:
            raise ValueError("Source path is required when provider is specified")
        paths = list(source) if isinstance(source, (list, tuple)) else [source]
        return [(provider, p, None) for p in paths]
    return [(p, samples / f"{p}_samples.json", PILOT[p]) for p in PILOT]


def run(
    out: Path | None,
    samples: Path = Path("samples"),
    provider: str | None = None,
    source: Path | list[Path] | tuple[Path, ...] | None = None,
    dry: bool = False,
    batch_size: int = 0,
    resume: bool = False,
    max_retries: int = 2,
) -> int:
    """
    Execute Layer 1 over pilot samples or native JSON array(s).

    Supports chunked `--batch-size`, atomic per-record writes, `--resume` from
    `checkpoint.json`, and per-record retry (`--max-retries`) on failures.
    """
    if batch_size < 0:
        raise ValueError("batch_size must be >= 0")
    if max_retries < 0:
        raise ValueError("max_retries must be >= 0")

    tasks = _normalize_sources(provider, samples, source)
    source_sigs = [
        {
            "provider": p,
            "file": path.name,
            "sha256": _file_sha256(path),
            "indices": indices,
        }
        for p, path, indices in tasks
    ]

    checkpoint_path = (out / "checkpoint.json") if out is not None else None
    checkpoint: dict[str, Any] = {
        "version": 1,
        "batch_size": batch_size,
        "sources": source_sigs,
        "providers": {},
    }
    times_by_key: dict[tuple[str, int], dict[str, Any]] = {}

    if not dry:
        assert out is not None and checkpoint_path is not None
        if resume:
            if not out.exists():
                raise FileNotFoundError(f"Cannot resume missing output directory: {out}")
            if not checkpoint_path.is_file():
                raise FileNotFoundError(f"Missing checkpoint.json in {out}")
            prev = json.loads(checkpoint_path.read_bytes())
            if prev.get("sources") != source_sigs:
                raise ValueError("Input files or SHA-256 digests do not match checkpoint.json")
            checkpoint = prev
            checkpoint["batch_size"] = batch_size
            meas_path = out / "measurements.json"
            if meas_path.is_file():
                for entry in json.loads(meas_path.read_bytes()):
                    times_by_key[(entry["provider"], int(entry["ordinal"]))] = entry
            if (out / "complete.json").is_file() and all(
                not pdata.get("failed") for pdata in checkpoint.get("providers", {}).values()
            ):
                total_done = sum(len(pdata.get("completed", [])) for pdata in checkpoint["providers"].values())
                print(f"Already complete ({total_done} records). Nothing to resume.", file=sys.stderr, flush=True)
                return total_done
        else:
            out.mkdir(parents=True, exist_ok=False, mode=0o700)
            for p, _, _ in tasks:
                (out / p).mkdir(exist_ok=True, mode=0o700)
            atomic_write_json(checkpoint_path, checkpoint)

    total_processed = 0
    total_failed = 0
    provider_ordinals: dict[str, int] = {}

    for p, path, indices in tasks:
        if not dry:
            assert out is not None and checkpoint_path is not None
            (out / p).mkdir(exist_ok=True, mode=0o700)
            pstate = checkpoint["providers"].setdefault(
                p, {"completed": [], "failed": {}, "total_records": 0}
            )
            completed_set = set(pstate.get("completed", []))
            failed_map: dict[str, Any] = dict(pstate.get("failed", {}))
        else:
            completed_set = set()
            failed_map = {}

        n = provider_ordinals.get(p, 0)
        batch_counter = 0
        rows = iter(ingest(p, path, indices))

        while True:
            row = next(rows, None)
            if row is None:
                break

            if not dry:
                assert out is not None
                p_dir = out / p
                if str(n) not in failed_map and (n in completed_set or _valid_pair(p_dir, n)):
                    if _valid_pair(p_dir, n):
                        completed_set.add(n)
                        n += 1
                        continue
                completed_set.discard(n)

            start = perf_counter_ns()
            try:
                cleaned, audit, _attempts = _clean_with_retries(row, max_retries=max_retries)
            except Exception as exc:
                if dry:
                    raise
                prev_attempts = int((failed_map.get(str(n)) or {}).get("attempts", 0))
                failed_map[str(n)] = {
                    "attempts": prev_attempts + max_retries + 1,
                    "error_type": type(exc).__name__,
                }
                total_failed += 1
                print(
                    f"{p} {n+1} FAILED ({type(exc).__name__})",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                elapsed = perf_counter_ns() - start
                peak_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                times_by_key[(p, n)] = dict(
                    provider=p, ordinal=n, elapsed_ns=elapsed, peak_kib=peak_kib
                )
                if not dry:
                    assert out is not None
                    p_dir = out / p
                    atomic_write_json(p_dir / f"{n:06d}.json", cleaned)
                    atomic_write_json(p_dir / f"{n:06d}.audit.json", audit)
                    completed_set.add(n)
                    failed_map.pop(str(n), None)
                total_processed += 1
                print(
                    f"{p} {n+1} {cleaned['status']} messages={len(cleaned['messages'])}",
                    file=sys.stderr,
                    flush=True,
                )

            n += 1
            batch_counter += 1

            if not dry and batch_size > 0 and batch_counter >= batch_size:
                assert out is not None and checkpoint_path is not None
                pstate["completed"] = sorted(completed_set)
                pstate["failed"] = failed_map
                pstate["total_records"] = max(int(pstate.get("total_records", 0)), n)
                atomic_write_json(out / "measurements.json", [times_by_key[k] for k in sorted(times_by_key)])
                atomic_write_json(checkpoint_path, checkpoint)
                batch_counter = 0
                gc.collect()
                rss_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                print(
                    f"[checkpoint] {p}: completed={len(completed_set)} failed={len(failed_map)} peak_rss={rss_mib:.1f} MiB",
                    file=sys.stderr,
                    flush=True,
                )

        provider_ordinals[p] = n
        del rows
        gc.collect()

        if not dry:
            assert checkpoint_path is not None
            pstate["completed"] = sorted(completed_set)
            pstate["failed"] = failed_map
            pstate["total_records"] = max(int(pstate.get("total_records", 0)), n)
            atomic_write_json(checkpoint_path, checkpoint)

    if not dry:
        assert out is not None
        ordered_times = [times_by_key[k] for k in sorted(times_by_key)]
        atomic_write_json(out / "measurements.json", ordered_times)
        remaining_failed = sum(
            len(pdata.get("failed", {})) for pdata in checkpoint["providers"].values()
        )
        if remaining_failed > 0:
            raise RuntimeError(
                f"Completed with {remaining_failed} failed record(s); re-run with --resume to retry."
            )
        total_completed = sum(
            len(pdata.get("completed", [])) for pdata in checkpoint["providers"].values()
        )
        atomic_write_json(out / "complete.json", dict(records=total_completed))
        return total_completed

    return total_processed
