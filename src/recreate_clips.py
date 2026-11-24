#!/usr/bin/env python3
"""Recreate the original training clips sampled from OLiV."""

import argparse
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

from oliv_common import (
    FFMPEG_OPTIONS, MANIFEST_DIR, add_generation_arguments, cli, extract_clip,
    extraction_command, prepare_outputs, print_command, read_csv, reject_unknown_sources,
    require_directory, require_sources,
)


@dataclass(frozen=True)
class Clip:
    video_id: str
    name: str
    start: str
    duration: str
    video_filter: str


def load_clips(path: Path = MANIFEST_DIR / "clip_commands.txt") -> list[Clip]:
    clips = []
    seen = set()
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            tokens = shlex.split(line)
            # The document is data, never a shell script. Only this command form is accepted.
            if (len(tokens) != 19 or tokens[:7] != ["ffmpeg", *FFMPEG_OPTIONS, "-i"]
                    or tokens[8] != "-ss" or tokens[10:17] != ["-t", "5", "-pix_fmt", "yuv420p", "-f", "yuv4mpegpipe", "-vf"]):
                raise ValueError(f"{path}:{line_number}: unexpected extraction command")
            match = re.fullmatch(r"\{target_dir\}/(clip[1-9][0-9]*_([A-Za-z0-9_-]{11})\.y4m)", tokens[-1])
            if not match or tokens[7] != f"{{source_dir}}/{match[2]}.mp4":
                raise ValueError(f"{path}:{line_number}: invalid source or output name")
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", tokens[9]) or match[1] in seen:
                raise ValueError(f"{path}:{line_number}: invalid timestamp or duplicate clip")
            seen.add(match[1])
            clips.append(Clip(match[2], match[1], tokens[9], tokens[11], tokens[17]))
    if not clips:
        raise ValueError(f"{path}: no clip commands")
    return clips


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
