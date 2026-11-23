#!/usr/bin/env python3
"""Sample new training clips from the OLiV source videos."""

import argparse
import hashlib
import json
import math
import random
import tempfile
from dataclasses import dataclass
from pathlib import Path

from oliv_common import (
    MANIFEST_DIR, add_generation_arguments, cli, extract_clip,
    extraction_command, prepare_outputs, print_command, read_csv, reject_unknown_sources,
    require_directory, require_sources, run_command,
)


CLIP_DURATION = 5
CROP_WIDTH, CROP_HEIGHT = 960, 540
TC_LOWER_BOUND = 0.075


@dataclass(frozen=True)
class Sample:
    name: str
    start: float
    video_filter: str


def number_of_samples(duration: float) -> int:
    if not math.isfinite(duration) or duration < 0:
        raise ValueError(f"Invalid source duration: {duration}")
    if duration <= 25:
        return int(duration // CLIP_DURATION)
    if duration <= 600:
        return int(5 + (15 - 5) / (600 - 25) * (duration - 25))
    return 15


def scale_length(length: int, factor: float) -> int:
    result = int(length * factor)
    return result + result % 2


def transform_filter(width: int, height: int, large: bool) -> str:
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid source dimensions: {width}x{height}")
    prefix = ""
    if height > width:
        prefix = "transpose=0,"
        width, height = height, width
    min_width, min_height = (1080, 1080) if large else (CROP_WIDTH, CROP_HEIGHT)
    out_width = min_width
    out_height = scale_length(height, out_width / width)
    if out_height < min_height:
        out_height = min_height
        out_width = scale_length(width, out_height / height)
    x, y = (out_width - CROP_WIDTH) // 2, (out_height - CROP_HEIGHT) // 2
    return f"{prefix}scale={out_width}:{out_height}:flags=lanczos,crop={CROP_WIDTH}:{CROP_HEIGHT}:{x}:{y}"


def plan_samples(identifier: str, duration: float, width: int, height: int, rng: random.Random) -> list[Sample]:
    count = number_of_samples(duration)
    if count == 0:
        return []
    section = duration / count
    samples = []
    for index in range(1, count + 1):
        start = section * (index - 1) + rng.randint(0, int(section) - CLIP_DURATION)
        large = rng.random() < 0.5
        samples.append(Sample(f"clip{index}_{identifier}.y4m", start, transform_filter(width, height, large)))
    return samples


def source_rng(seed: int, identifier: str) -> random.Random:
    # A source's draws should not depend on directory order or which other sources are processed.
    digest = hashlib.sha256(f"{seed}:{identifier}".encode("ascii")).digest()
    return random.Random(int.from_bytes(digest, "big"))


def load_descriptions() -> dict[str, dict[str, str]]:
    return {row["video_id"]: row for row in read_csv(
        MANIFEST_DIR / "source_videos_description.csv", {"video_id", "duration", "resolution"}
    )}


def source_metadata(identifier: str, descriptions: dict[str, dict[str, str]]) -> tuple[float, int, int]:
    row = descriptions[identifier]
    duration = float(row["duration"])
    width, height = map(int, row["resolution"].split("x"))
    number_of_samples(duration)  # Validate even when there are no samples to extract.
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid dimensions for {identifier}: {width}x{height}")
    return duration, width, height


def temporal_complexity_from_sizes(iframe: list[int], pframe: list[int]) -> float:
    if len(iframe) != len(pframe) or len(iframe) < 2 or any(size <= 0 for size in iframe + pframe):
        raise ValueError("Complexity encodes must contain matching frame counts and at least two frames with positive sizes")
    pixels = CROP_WIDTH * CROP_HEIGHT
    # Average the per-frame P/I bpp ratios, excluding the first frame.
    ratios = [(p * 8 / pixels) / (i * 8 / pixels) for i, p in zip(iframe[1:], pframe[1:])]
    return sum(ratios) / len(ratios)


def temporal_complexity(path: Path, ffmpeg: str, ffprobe: str) -> float:
    with tempfile.TemporaryDirectory(prefix=".complexity-", dir=path.parent) as scratch:
        sizes = []
        for label, gop in (("iframe", "1"), ("pframe", "-1")):
            encoded = Path(scratch) / f"{label}.mp4"
            run_command([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-c:v", "libx264",
                "-x264-params", "scenecut=0:bframes=0", "-g", gop, "-crf", "28", str(encoded),
            ])
            frames = json.loads(run_command([
                ffprobe, "-hide_banner", "-loglevel", "error", "-select_streams", "v:0",
                "-show_frames", "-show_entries", "frame=pkt_size", "-of", "json", str(encoded),
            ], capture=True)).get("frames", [])
            if not frames or any("pkt_size" not in frame for frame in frames):
                raise ValueError(f"Cannot read encoded frame sizes for {path.name}")
            sizes.append([int(frame["pkt_size"]) for frame in frames])
        return temporal_complexity_from_sizes(*sizes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_generation_arguments(parser, sampling=True)
    args = parser.parse_args()
    source_dir = require_directory(args.source_dir)
    descriptions = load_descriptions()
    reject_unknown_sources(source_dir, set(descriptions))
    if args.test:
        if args.test not in descriptions:
            parser.error(f"Video ID is not in the OLiV source manifest: {args.test}")
        identifiers = [args.test]
    else:
        identifiers = sorted(descriptions)
    require_sources(source_dir, identifiers)

    plans = []
    for identifier in identifiers:
        metadata = source_metadata(identifier, descriptions)
        samples = plan_samples(identifier, *metadata, source_rng(args.seed, identifier))
        plans.append((identifier, samples))
    names = [sample.name for _, samples in plans for sample in samples]
    target_dir = prepare_outputs(source_dir, args.target_dir, names,
                                 overwrite=args.overwrite, dry_run=args.dry_run)

    kept = rejected = 0
    for index, (identifier, samples) in enumerate(plans, 1):
        if not args.dry_run:
            print(f"[{index}/{len(plans)}] {identifier}: {len(samples)} candidate(s)", flush=True)
        for sample in samples:
            target = target_dir / sample.name
            command = extraction_command(args.ffmpeg, source_dir / f"{identifier}.mp4",
                                         target, str(sample.start), str(CLIP_DURATION), sample.video_filter)
            if args.dry_run:
                print_command(command)
                continue
            with tempfile.TemporaryDirectory(prefix=".oliv-sample-", dir=target_dir) as scratch:
                candidate = Path(scratch) / sample.name
                extract_clip([*command[:-1], str(candidate)], candidate)
                tc = temporal_complexity(candidate, args.ffmpeg, args.ffprobe)
                if tc < TC_LOWER_BOUND:
                    rejected += 1
                    if args.overwrite:
                        target.unlink(missing_ok=True)
                    print(f"Rejected {sample.name}: TC={tc:.6f}", flush=True)
                else:
                    candidate.replace(target)
                    kept += 1
                    print(f"Kept {sample.name}: TC={tc:.6f}", flush=True)
    if not args.dry_run:
        print(f"Finished: {kept} kept, {rejected} rejected. Clips are raw ffmpeg Y4Ms.")


if __name__ == "__main__":
    cli(main)
