#!/usr/bin/env python3
"""Generate the six saved smOLiV windows from each original OLiV training clip."""

import argparse
import csv
import re
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from oliv_common import MANIFEST_DIR, cli, prepare_outputs, require_directory, video_id
from recreate_clips import load_clips

WINDOW = 7
FRAME_BYTES = 960 * 540 * 3 // 2


def load_selections(path, inventory):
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


@lru_cache(maxsize=4)
def filter_taps(width):
    # At 2:1 reduction the antialiased bicubic kernel samples eight input pixels.
    indices = 2 * np.arange(width // 2)[:, None] + np.arange(-3, 5)
    weights = np.array([-3, -9, 29, 111, 111, 29, -9, -3], dtype=np.float32)
    valid = (indices >= 0) & (indices < width)
    weights = weights * valid
    weights /= weights.sum(axis=1, keepdims=True)
    return tuple(zip(indices.clip(0, width - 1).T, weights.T, (valid.cumsum(axis=1) > 5).T))


def half_axis(plane):
    result = np.zeros((plane.shape[0], plane.shape[1] // 2), dtype=np.float32)
    for indices, weights, fused in filter_taps(plane.shape[1]):
        # The FCVSR PyTorch 2.9.1 CPU build rounds the first five valid products
        # separately. Remaining taps use one rounding per multiply-add.
        samples = plane[:, indices]
        separate = result + samples * weights
        if fused.any():
            combined = result + samples.astype(np.float64) * weights
            result = np.where(fused, combined.astype(np.float32), separate)
        else:
            result = separate
    return result


def resize_frame(payload):
    pixels = np.frombuffer(payload, dtype=np.uint8)
    planes = np.split(pixels, [960 * 540, 960 * 540 + 480 * 270])
    output = []
    for plane, width, top, bottom in zip(planes, (960, 480, 480), (8, 4, 4), (6, 3, 3)):
        horizontal = half_axis(plane.reshape(-1, width))
        resized = half_axis(horizontal.T).T
        output.append(resized.round().clip(0, 255).astype(np.uint8)[top:-bottom].tobytes())
    return b"".join(output)


def output_header(line):
    tokens = line.split()
    if tokens[:1] != [b"YUV4MPEG2"] or not line.endswith(b"\n"):
        raise ValueError("invalid Y4M header")
    fields = {}
    for token in tokens[1:]:
        key = token[:1]
        if key in b"WHFICA":
            if key in fields:
                raise ValueError("duplicate Y4M header field")
            fields[key] = token
    if (fields.get(b"W"), fields.get(b"H")) != (b"W960", b"H540") or fields.get(b"C") not in (
            b"C420", b"C420jpeg", b"C420mpeg2", b"C420paldv"):
        raise ValueError("expected a 960x540 8-bit YUV420 clip")
    if not re.fullmatch(rb"F[1-9][0-9]*:[1-9][0-9]*", fields.get(b"F", b"")):
        raise ValueError("invalid source frame rate")
    keep = (b"F", b"I", b"A", b"C", b"XYSCSS=", b"XCOLORRANGE=", b"XCOLOR_PRIMARIES=",
            b"XTRANSFER_CHARACTERISTICS=", b"XMATRIX_COEFFICIENTS=")
    return b" ".join([b"YUV4MPEG2 W480 H256", *(t for t in tokens[1:] if t.startswith(keep)),
                      b"XFCVSR_CHROMA_DOWNSAMPLE=2\n"])


def output_name(name, index):
    return f"{Path(name).stem}_smoliv_{index}.y4m"


def generate(source, target, starts):
    frames = {}
    needed = {i for start in starts for i in range(start, start + WINDOW)}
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
    with TemporaryDirectory(prefix=".oliv-", dir=target) as staging:
        for index, start in enumerate(starts):
            name = output_name(source.name, index)
            pending = Path(staging) / name
            with pending.open("wb") as out:
                out.write(header)
                for i in range(start, start + WINDOW):
                    out.write(b"FRAME\n")
                    out.write(frames[i])
            pending.replace(target / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("target_dir", type=Path)
    parser.add_argument("--test", type=video_id, metavar="VIDEO_ID")
    parser.add_argument("--dry-run", action="store_true", help="Print windows without reading pixels")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing output windows")
    args = parser.parse_args()
    source = require_directory(args.source_dir)
    clips = load_clips()
    selections = load_selections(MANIFEST_DIR / "smoliv_selections.csv", {c.name for c in clips})
    names = [c.name for c in clips if args.test is None or c.video_id == args.test]
    if not names:
        parser.error(f"Unknown OLiV video ID: {args.test}")
    missing = [name for name in names if not (source / name).is_file()]
    if missing:
        raise ValueError(f"Missing {len(missing)} training clips (first: {missing[0]})")
    outputs = [output_name(name, i) for name in names for i in range(6)]
    target = prepare_outputs(source, args.target_dir, outputs, overwrite=args.overwrite, dry_run=args.dry_run)
    if args.dry_run:
        for name in names:
            for index, start in enumerate(selections[name]):
                print(f"{name} frames {start}..{start + WINDOW - 1} -> {target / output_name(name, index)}")
        return
    for name in names:
        generate(source / name, target, selections[name])
        print(f"Created six windows from {name}", flush=True)


if __name__ == "__main__":
    cli(main)
