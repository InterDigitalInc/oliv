#!/usr/bin/env python3
"""Recreate the original training clips sampled from OLiV."""

import argparse

from oliv_common import (
    MANIFEST_DIR, add_generation_arguments, cli, extract_clip,
    extraction_command, load_clips, prepare_outputs, print_command, read_csv, reject_unknown_sources,
    require_directory, require_sources,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_generation_arguments(parser)
    args = parser.parse_args()
    source_dir = require_directory(args.source_dir)
    expected_ids = {row["video_id"] for row in read_csv(
        MANIFEST_DIR / "source_video_checksums.csv", {"video_id", "checksum"}
    )}
    reject_unknown_sources(source_dir, expected_ids)
    clips = load_clips()
    identifiers = {clip.video_id for clip in clips}
    if identifiers != expected_ids:
        raise ValueError("Clip commands and checksum manifest do not describe the same source IDs")
    if args.test:
        clips = [clip for clip in clips if clip.video_id == args.test]
        if not clips:
            parser.error(f"Video ID is not in the OLiV sample command manifest: {args.test}")
    require_sources(source_dir, sorted({clip.video_id for clip in clips}))
    target_dir = prepare_outputs(source_dir, args.target_dir, [clip.name for clip in clips],
                                 overwrite=args.overwrite, dry_run=args.dry_run)

    for count, clip in enumerate(clips, 1):
        target = target_dir / clip.name
        command = extraction_command(args.ffmpeg, source_dir / f"{clip.video_id}.mp4",
                                     target, clip.start, clip.duration, clip.video_filter)
        if args.dry_run:
            print_command(command)
        else:
            extract_clip(command, target)
            print(f"[{count}/{len(clips)}] Created {clip.name}", flush=True)


if __name__ == "__main__":
    cli(main)
