#!/usr/bin/env python3
"""Verify the OLiV source videos against SHA-256 checksums."""

import argparse
import hashlib
import re
import sys
from pathlib import Path

from oliv_common import MANIFEST_DIR, cli, read_csv, reject_unknown_sources, require_directory, video_id


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Directory containing <ID>.mp4 source videos")
    parser.add_argument("--test", type=video_id, metavar="VIDEO_ID", help="Calculate and verify the checksum of only this source ID")
    args = parser.parse_args()

    source_dir = require_directory(args.source_dir)
    rows = read_csv(MANIFEST_DIR / "source_video_checksums.csv", {"video_id", "checksum"})
    if any(not re.fullmatch(r"[0-9a-fA-F]{64}", row["checksum"]) for row in rows):
        raise ValueError("Checksum manifest contains an invalid SHA-256 digest")
    expected_ids = {row["video_id"] for row in rows}
    reject_unknown_sources(source_dir, expected_ids)
    if args.test:
        rows = [row for row in rows if row["video_id"] == args.test]
        if not rows:
            parser.error(f"Video ID is not in the OLiV checksum manifest: {args.test}")

    passed = missing = mismatched = unreadable = 0
    for count, row in enumerate(rows, 1):
        identifier, expected = row["video_id"], row["checksum"].lower()
        path = source_dir / f"{identifier}.mp4"
        try:
            actual = sha256(path)
        except FileNotFoundError:
            missing += 1
            print(f"MISSING {path.name}", file=sys.stderr)
        except OSError as error:
            unreadable += 1
            print(f"UNREADABLE {path.name}: {error}", file=sys.stderr)
        else:
            if actual != expected:
                mismatched += 1
                print(f"MISMATCH {path.name}: expected {expected}, got {actual}", file=sys.stderr)
            else:
                passed += 1
                if args.test:
                    print(f"OK {path.name}: {actual}")
        if count % 100 == 0:
            print(f"Checked {count}/{len(rows)} sources", flush=True)

    print(f"Checked {len(rows)} source(s): {passed} correct, {missing} missing, "
          f"{mismatched} mismatched, {unreadable} unreadable.", flush=True)
    if missing or mismatched or unreadable:
        raise SystemExit(1)


if __name__ == "__main__":
    cli(main)
