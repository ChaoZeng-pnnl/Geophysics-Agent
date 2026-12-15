"""Run the ingest pipeline on local files, without AWS.

    python -m etl.cli data/*.csv --out /tmp/processed
    python -m etl.cli sheet.xlsx --out /tmp/processed --start-at 2024-08-28

This is the same code path the Lambda runs, so what passes here is what will
happen in the cloud.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from etl.pipeline import process
from etl.schema import IngestError, Sidecar
from etl.storage import Storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest SIP files into clean storage")
    parser.add_argument("files", nargs="+", help="Files to ingest")
    parser.add_argument("--out", required=True, help="Output root: a directory or an s3:// URI")
    parser.add_argument("--sidecar", help="JSON file of confirmed metadata applied to every input")
    parser.add_argument(
        "--start-at",
        help="Anchor date (YYYY-MM-DD) for monitoring sheets whose time column is elapsed time",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    sidecar = Sidecar()
    if args.sidecar:
        sidecar = Sidecar(**json.loads(Path(args.sidecar).read_text()))
    if args.start_at:
        sidecar.measured_at = datetime.fromisoformat(args.start_at)

    processed = Storage(args.out)
    failures = 0
    for name in args.files:
        path = Path(name)
        try:
            manifest = process(
                raw=path.read_bytes(),
                filename=path.name,
                sidecar=sidecar,
                processed=processed,
                raw_uri=str(path.resolve()),
            )
        except IngestError as exc:
            print(f"FAILED  {path.name}: {exc}", file=sys.stderr)
            failures += 1
            continue

        if manifest is None:
            print(f"SKIPPED {path.name}: already ingested")
            continue
        print(
            f"OK      {path.name} -> series={manifest.series} run={manifest.run_id} "
            f"({manifest.kind}, {manifest.n_rows} rows)"
        )

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
