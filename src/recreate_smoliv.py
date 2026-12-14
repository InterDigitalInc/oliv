#!/usr/bin/env python3
"""Generate the six saved smOLiV windows from each original OLiV training clip."""

import argparse
import csv
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from oliv_common import MANIFEST_DIR, cli, load_clips, prepare_outputs, require_directory, video_id
from smoliv_downsample import resize_frame

WINDOW = 7
FRAME_BYTES = 960 * 540 * 3 // 2


def load_selections(path: Path, inventory: set[str]) -> dict[str, tuple[int, ...]]:
    selections = {}
    with path.open(newline="", encoding="ascii") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != ["video_id", "clip_index", *(f"start_{i}" for i in range(6))]:
            raise ValueError(f"{path}: unexpected CSV header")
        for row in reader:
            if len(row) != 8 or any(not value.isdecimal() for value in row[1:]):
                raise ValueError(f"{path}:{reader.line_num}: expected a video ID, clip index and six unsigned frame indices")
            identifier, index, *values = row
            name = f"clip{index}_{identifier}.y4m"
            starts = tuple(map(int, values))
            if name not in inventory or name in selections or len(set(starts)) != 6:
                raise ValueError(f"{path}:{reader.line_num}: invalid clip or duplicate selection: {name}")
            selections[name] = starts
    if missing := inventory - selections.keys():
        raise ValueError(f"{path}: missing selections for {min(missing)} ({len(missing)} clips)")
    return selections


def output_header(line: bytes) -> bytes:
    tokens = line.split()
    if tokens[:1] != [b"YUV4MPEG2"] or not line.endswith(b"\n"):
        raise ValueError("invalid Y4M header")
    # FFmpeg versions may reorder fields or add extension tags.
    fields = {tag[:1]: tag for tag in tokens[1:] if not tag.startswith(b"X")}
    if (fields.get(b"W"), fields.get(b"H")) != (b"W960", b"H540") or fields.get(b"C") not in (
            b"C420", b"C420jpeg", b"C420mpeg2", b"C420paldv"):
        raise ValueError("expected a 960x540 8-bit YUV420 clip")
    if not re.fullmatch(rb"F[1-9][0-9]*:[1-9][0-9]*", fields.get(b"F", b"")):
        raise ValueError("invalid source frame rate")
    tags = [tag for tag in tokens[1:] if tag.startswith((b"F", b"I", b"A", b"C", b"XCOLORRANGE="))]
    header = b" ".join([b"YUV4MPEG2 W480 H256", *tags]) + b"\n"
    if len(header) > 96:
        raise ValueError("output Y4M header exceeds FFmpeg 4.4's 96-byte limit")
    return header


def write_windows(source: Path, target_dir: Path, windows: dict[str, int]) -> None:
    frames = {}
    needed = {i for start in windows.values() for i in range(start, start + WINDOW)}
    try:
        with source.open("rb") as stream:
            header = output_header(stream.readline(8192))
            for i in range(max(needed) + 1):
                marker = stream.readline(8192)
                if not marker.endswith(b"\n") or marker.split()[:1] != [b"FRAME"]:
                    raise ValueError(f"missing or invalid frame {i}")
                if i in needed:
                    payload = stream.read(FRAME_BYTES)
                    if len(payload) != FRAME_BYTES:
                        raise ValueError(f"truncated frame {i}")
                    frames[i] = resize_frame(payload)
                else:
                    stream.seek(FRAME_BYTES, 1)
    except ValueError as error:
        raise ValueError(f"{source}: {error}") from error
    with TemporaryDirectory(prefix=".oliv-", dir=target_dir) as staging:
        for name, start in windows.items():
            pending = Path(staging) / name
            with pending.open("wb") as out:
                out.write(header)
                for i in range(start, start + WINDOW):
                    out.write(b"FRAME\n")
                    out.write(frames[i])
            pending.replace(target_dir / name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="Directory containing the original OLiV training clips")
    parser.add_argument("target_dir", type=Path, help="Directory for output Y4M clips")
    parser.add_argument("--test", type=video_id, metavar="VIDEO_ID", help="Process only this source video ID")
    parser.add_argument("--dry-run", action="store_true", help="Print windows without reading pixels")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing output clips with the same names")
    args = parser.parse_args()
    source_dir = require_directory(args.source_dir)
    clips = load_clips()
    selections = load_selections(MANIFEST_DIR / "smoliv_selections.csv", {clip.name for clip in clips})
    if args.test:
        clips = [clip for clip in clips if clip.video_id == args.test]
        if not clips:
            parser.error(f"Video ID is not in the OLiV sample command manifest: {args.test}")
    missing = [clip.name for clip in clips if not (source_dir / clip.name).is_file()]
    if missing:
        raise ValueError(f"Missing {len(missing)} training clips (first: {missing[0]})")
    windows_by_clip = {}
    for clip in clips:
        stem = Path(clip.name).stem
        windows_by_clip[clip.name] = {f"{stem}_smoliv_{index}.y4m": start
                                      for index, start in enumerate(selections[clip.name])}
    outputs = [name for windows in windows_by_clip.values() for name in windows]
    target_dir = prepare_outputs(source_dir, args.target_dir, outputs,
                                 overwrite=args.overwrite, dry_run=args.dry_run)

    for count, clip in enumerate(clips, 1):
        windows = windows_by_clip[clip.name]
        if args.dry_run:
            for name, start in windows.items():
                target = target_dir / name
                print(f"{clip.name} frames {start}..{start + WINDOW - 1} -> {target}")
        else:
            write_windows(source_dir / clip.name, target_dir, windows)
            print(f"[{count}/{len(clips)}] Created six windows from {clip.name}", flush=True)


if __name__ == "__main__":
    cli(main)
