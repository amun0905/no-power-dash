"""Command line entry point.

    nodash list
    nodash update [DATASET ...]
    nodash backfill DATASET [--start 2024-01-01] [--end 2024-06-01] [--no-resume]
    nodash status [--fail-on-stale]
    nodash export
    nodash probe [DATASET ...]     fetch a few recent days per dataset and print what came back (no writes)

Storage location: --store, or env NODASH_STORE (default ./data).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

from . import pipeline
from .registry import load_registry
from .sources import SourceNotConfigured, get_client, is_configured
from .storage import Store

log = logging.getLogger("nodash")


def _dt(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _pick(registry, names):
    if not names:
        return list(registry.values())
    unknown = [n for n in names if n not in registry]
    if unknown:
        sys.exit(f"Unknown dataset(s): {unknown}. Known: {sorted(registry)}")
    return [registry[n] for n in names]


BACKFILL_FLAG = "web/backfill.json"     # read by site/status.js to show "updates paused" on the dashboard


def _set_backfill_flag(store: Store, running: bool, datasets: list[str] | None = None) -> None:
    """Best effort: a failure here must never stop a backfill or an update."""
    path = f"{store.root}/{BACKFILL_FLAG}"
    try:
        if not running:
            if not store.fs.exists(path):
                return
            with store.fs.open(path, "rb") as f:
                if not json.loads(f.read()).get("running"):
                    return
        body = {"running": running, "datasets": datasets or [], ("started" if running else "finished"):
                datetime.now(timezone.utc).isoformat(timespec="seconds")}
        store.write_json(path, body, compact=True)
    except Exception as e:
        log.warning("could not write %s: %s", BACKFILL_FLAG, e)


def probe(specs, days: float) -> int:
    import pandas as pd
    from .transform import normalise
    bad = 0
    now = pipeline.utcnow()
    for spec in specs:
        back = max(days, float(spec.options.get("bootstrap_days", 0)) if spec.options.get("backfill") == "single" else days)
        if spec.source == "nve":
            back = 30
        print(f"\n=== {spec.name} ({spec.source})")
        try:
            t0 = datetime.now()
            frames = [f for f in get_client(spec.source).fetch(spec, now - timedelta(days=back), now + timedelta(days=spec.horizon_days)) if len(f)]
            df = normalise(pd.concat(frames, ignore_index=True), spec) if frames else pd.DataFrame()
            print(f"{len(df)} rows in {(datetime.now() - t0).total_seconds():.0f} s")
            if len(df):
                with pd.option_context("display.width", 250, "display.max_columns", 30):
                    print(df.iloc[[0, 1, 2, -3, -2, -1]] if len(df) > 6 else df)
        except SourceNotConfigured as e:
            print("skipped:", e)
        except Exception as e:
            log.exception("probe failed for %s", spec.name)
            print("FAILED:", e); bad += 1
    return 1 if bad else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="nodash")
    p.add_argument("--store", default=os.getenv("NODASH_STORE", "./data"))
    p.add_argument("--config", default=os.getenv("NODASH_CONFIG"))
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list")
    u = sub.add_parser("update"); u.add_argument("datasets", nargs="*")
    b = sub.add_parser("backfill")
    b.add_argument("datasets", nargs="+")
    b.add_argument("--start", type=_dt, help="default: dataset's configured start")
    b.add_argument("--end", type=_dt)
    b.add_argument("--no-resume", action="store_true")
    s = sub.add_parser("status"); s.add_argument("--fail-on-stale", action="store_true")
    sub.add_parser("export", help="write web/*.json for the website")
    pr = sub.add_parser("probe", help="fetch recent rows per dataset and print them (no writes)")
    pr.add_argument("datasets", nargs="*"); pr.add_argument("--days", type=float, default=3)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    registry = load_registry(a.config)

    if a.cmd == "list":
        for spec in registry.values():
            print(f"{spec.name:24s} {spec.source:8s} {spec.description}")
        return 0

    if a.cmd == "probe":
        return probe(_pick(registry, a.datasets), a.days)

    store = Store(a.store)
    failures = []

    if a.cmd == "update":
        # updates and backfills never run at the same time (one GitHub concurrency group), so an update starting
        # means any backfill has ended, even one that was stopped before it could clear the flag itself
        _set_backfill_flag(store, False)
        for spec in _pick(registry, a.datasets):
            try:
                pipeline.update(spec, store)
            except SourceNotConfigured as e:
                log.warning("%s: %s", spec.name, e)
            except Exception:  # keep going: one broken feed shouldn't stop the others
                log.exception("update failed for %s", spec.name)
                failures.append(spec.name)

    elif a.cmd == "backfill":
        specs = _pick(registry, a.datasets)
        _set_backfill_flag(store, True, [s.name for s in specs])
        try:
            for spec in specs:
                start = a.start or datetime.combine(spec.start, datetime.min.time(), tzinfo=timezone.utc)
                try:
                    print(spec.name, pipeline.backfill(spec, store, start, a.end, resume=not a.no_resume))
                except SourceNotConfigured as e:
                    log.warning("%s: %s", spec.name, e)
                except Exception:
                    log.exception("backfill failed for %s", spec.name)
                    failures.append(spec.name)
        finally:
            _set_backfill_flag(store, False)

    elif a.cmd == "status":
        report = [pipeline.freshness(spec, store) if is_configured(spec.source)
                  else {"dataset": spec.name, "skipped": "source not configured", "stale": False}
                  for spec in registry.values()]
        print(json.dumps(report, indent=2))
        if a.fail_on_stale:
            failures = [r["dataset"] for r in report if r["stale"]]

    elif a.cmd == "export":
        from .export import EXPORTS
        for name, fn in EXPORTS.items():
            try:
                fn(store, registry)
            except Exception:
                log.exception("export %s failed", name)
                failures.append(f"export:{name}")

    if a.cmd in ("update", "backfill"):
        manifests = [m for spec in registry.values() if (m := store.manifest(spec))]
        store.write_catalog(manifests)

    if failures:
        log.error("Failed/stale: %s", failures)
        return 1
    return 0


def run() -> None:
    """Console entry point. Exits without Python's interpreter teardown: the S3 client's background
    event-loop thread and pyarrow's thread pool occasionally abort at shutdown ("terminate called
    without an active exception", exit 134) after all work has finished. Every file is closed and
    every upload complete by the time main() returns, so skipping teardown is safe."""
    rc = 1
    try:
        rc = main()
    except SystemExit as exc:  # e.g. sys.exit("Unknown dataset(s) ...")
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
            rc = 1
        else:
            rc = exc.code or 0
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        logging.shutdown()
        os._exit(rc if isinstance(rc, int) else 1)


if __name__ == "__main__":
    run()
