"""Shared file handling and ffmpeg execution for the OLiV command-line tools."""

import argparse
import csv
import re
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


MANIFEST_DIR = Path(__file__).resolve().parent.parent / "manifest"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
FFMPEG_OPTIONS = ["-y", "-hide_banner", "-nostats", "-loglevel", "error"]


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


def video_id(value: str) -> str:
    if not VIDEO_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("video ID must contain 11 letters, digits, '-' or '_'")
    return value


def read_csv(path: Path, required_columns: set[str]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or not required_columns.issubset(reader.fieldnames):
            raise ValueError(f"{path}: required columns: {', '.join(sorted(required_columns))}")
        rows = list(reader)
    seen = set()
    for line, row in enumerate(rows, 2):
        if None in row or any(not row.get(key) for key in required_columns):
            raise ValueError(f"{path}:{line}: incomplete or malformed record")
        identifier = row["video_id"]
        if not VIDEO_ID.fullmatch(identifier) or identifier in seen:
            raise ValueError(f"{path}:{line}: invalid or duplicate video ID: {identifier!r}")
        seen.add(identifier)
    if not rows:
        raise ValueError(f"{path}: no video records")
    return rows


def require_directory(path: Path) -> Path:
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Source directory does not exist: {path}")
    return path


def reject_unknown_sources(source_dir: Path, identifiers: set[str]) -> None:
    expected_names = {f"{identifier}.mp4" for identifier in identifiers}
    extra = sorted(
        path.name for path in source_dir.iterdir()
        if path.suffix.lower() == ".mp4" and path.name not in expected_names
    )
    if extra:
        raise ValueError(
            "MP4 files outside the OLiV source manifest: " + ", ".join(extra)
            + ". Source MP4s must be named <ID>.mp4 using IDs from the manifest."
        )


def require_sources(source_dir: Path, identifiers: list[str]) -> None:
    missing = [identifier for identifier in identifiers if not (source_dir / f"{identifier}.mp4").is_file()]
    if missing:
        raise ValueError(
            f"Missing {len(missing)} source video(s): "
            + ", ".join(f"{identifier}.mp4" for identifier in missing)
        )


def add_generation_arguments(parser: argparse.ArgumentParser, *, sampling: bool = False) -> None:
    parser.add_argument("source_dir", type=Path, help="Directory containing <ID>.mp4 source videos")
    parser.add_argument("target_dir", type=Path, help="Directory for output Y4M clips")
    parser.add_argument("--test", type=video_id, metavar="VIDEO_ID", help="Process only this source video ID")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg executable (default: ffmpeg on PATH)")
    if sampling:
        parser.add_argument("--ffprobe", default="ffprobe", help="ffprobe executable for temporal-complexity frame sizes (default: ffprobe on PATH)")
        parser.add_argument("--seed", type=int, default=0, help="Sampling seed (default: 0)")
    parser.add_argument("--dry-run", action="store_true", help="Print extraction commands without writing clips or measuring complexity")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing output clips with the same names")


def prepare_outputs(source_dir: Path, target_dir: Path, names: list[str], *, overwrite: bool, dry_run: bool) -> Path:
    target_dir = target_dir.expanduser().resolve()
    if target_dir == source_dir:
        raise ValueError("Source and target directories must differ")
    if target_dir.exists() and not target_dir.is_dir():
        raise ValueError(f"Target is not a directory: {target_dir}")
    conflicts = [name for name in names if (target_dir / name).exists()]
    if conflicts and not overwrite:
        raise ValueError(
            f"{len(conflicts)} output clip(s) already exist (first: {conflicts[0]}). "
            "Choose another target directory or pass --overwrite."
        )
    if not dry_run:
        target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def extraction_command(ffmpeg: str, source: Path, target: Path, start: str, duration: str, video_filter: str) -> list[str]:
    # Apply -ss after -i, as specified in the clip extraction commands.
    return [ffmpeg, *FFMPEG_OPTIONS, "-i", str(source), "-ss", start, "-t", duration,
            "-pix_fmt", "yuv420p", "-f", "yuv4mpegpipe", "-vf", video_filter, str(target)]


def print_command(command: list[str]) -> None:
    print(shlex.join(command), flush=True)


def run_command(command: list[str], *, capture: bool = False) -> str:
    result = subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout if capture else ""


def extract_clip(command: list[str], target: Path) -> None:
    """Generate a complete raw Y4M before publishing it at the requested path."""
    # Keeping staging files beside the target permits an atomic final rename.
    with tempfile.TemporaryDirectory(prefix=".oliv-", dir=target.parent) as staging:
        pending = Path(staging) / target.name
        run_command([*command[:-1], str(pending)])
        with pending.open("rb") as clip:
            if not clip.readline().startswith(b"YUV4MPEG2 ") or not clip.readline().startswith(b"FRAME"):
                raise ValueError(f"ffmpeg produced no Y4M frames for {target.name}")
        pending.replace(target)


def cli(main) -> None:
    try:
        main()
    except (OSError, ValueError, csv.Error, UnicodeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Error: {error}") from None
    except KeyboardInterrupt:
        raise SystemExit("Interrupted") from None
