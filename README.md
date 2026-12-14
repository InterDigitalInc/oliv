![OLiV logo](assets/oliv_logo.png)

This repository accompanies the OLiV paper ([PLACEHOLDER]).

OLiV is a dataset of 7,887 source videos. This repository provides tools to verify
those videos, recreate the original 47,026 training clips sampled from them, and
sample a new set of training clips using the sampling scheme developed for OLiV.

See [Dataset examples and complexity](#dataset-examples-and-complexity) for the
contact sheet and MSU complexity scatter plot from the paper.

We use Python 3.10 or later. The MP4 verification, extraction and sampling scripts use only the standard library.
Clip extraction requires `ffmpeg`; fresh sampling also requires `ffprobe` and an
ffmpeg build with the `libx264` encoder. Sampling uses the source duration and
resolution recorded in [the source descriptions](manifest/source_videos_description.csv).
`ffprobe` measures encoded frame sizes for the temporal-complexity filter.

The source descriptions give the video title, channel name and ID, search term used,
format, resolution, FPS, duration (in seconds), and URL for each source video. "Format"
is a YouTube-specific tag that indicates encode information for the source video.

Run commands from `src/`. The examples use [uv](https://docs.astral.sh/uv/);
`python` can also run the scripts directly in an appropriate Python environment.
Manifest locations are resolved relative to the scripts, independently of the
working directory.

```bash
cd src
```

Make sure to arrange source files in one directory with names `<ID>.mp4`, where `<ID>`
is the 11-character YouTube ID. For example:

```text
sources/
  B5OHf79xu4I.mp4
  B5xddZgl008.mp4
  ...
```

The three MP4 tools reject MP4 files unless they are named exactly `<ID>.mp4` for an
OLiV video ID listed in the source manifests. Full runs require all 7,887 sources.
For a small test, provide one source and pass `--test VIDEO_ID`; other OLiV sources
may be absent in this mode. Non-OLiV MP4s are rejected in test mode too.

## Verifying source videos

`src/verify_source_videos.py` streams SHA-256 hashes and compares them with
[the source checksum manifest](manifest/source_video_checksums.csv). A full run
checks every required source, reports all missing, unreadable, or mismatched files,
and exits with a nonzero status if any fail. Unexpected MP4s stop the run before
any checksums are calculated.

```bash
uv run python verify_source_videos.py /path/to/sources
uv run python verify_source_videos.py /path/to/sources --test B5OHf79xu4I
```

`--test VIDEO_ID` calculates and verifies that specific source's checksum. IDs beginning with `-`
can be supplied as `--test=-abcdefghij` in all three scripts.

## Reporting unavailable sources or license changes

If a listed YouTube video is unavailable or is no longer compatible with this dataset (e.g. the license changed to be more restrictive), open a GitHub issue on this repo.
Note the 11-character video ID, which follows from the corresponding YouTube URL
`https://www.youtube.com/watch?v=<ID>`.

If the video ID already has an issue, add your observation there.

If there is no reported issue, then include the video ID, the URL from the source manifest, the date
you checked it, and what YouTube showed (screenshot or otherwise). For a license change, include the
license label or notice you saw.

## Recreating the original clips

After verifying sources, run:

```bash
uv run python recreate_clips.py /path/to/sources /path/to/oliv-clips
uv run python recreate_clips.py /path/to/sources /path/to/test-clips --test B5OHf79xu4I
```

[The command document](manifest/clip_commands.txt) records the original training
clips' extraction commands, with input and output directories replaced by
`{source_dir}` and `{target_dir}` placeholders. The script resolves these using
the paths you supply. It does not recalculate temporal complexity because the
document already identifies the clips retained by that filter.

Here is an example command used in clip extraction:

```text
ffmpeg -y -hide_banner -nostats -loglevel error -i '{source_dir}/B5OHf79xu4I.mp4' -ss 11.0 -t 5 -pix_fmt yuv420p -f yuv4mpegpipe -vf scale=960:540:flags=lanczos,crop=960:540:0:0 '{target_dir}/clip1_B5OHf79xu4I.y4m'
```

## Sampling a new training clip dataset

`src/sample_training_clips.py` samples a new set of training clips from the OLiV
source videos. Use a separate output directory from the recreated clips because
the naming convention is the same.

```bash
uv run python sample_training_clips.py /path/to/sources /path/to/new-clips
uv run python sample_training_clips.py /path/to/sources /path/to/test-new-clips --test B5OHf79xu4I
uv run python sample_training_clips.py /path/to/sources /path/to/new-clips --seed 42
```

The default seed is 0. Each source has its own random sequence derived from the
seed and its video ID, so sampling choices are independent of directory order and
are the same in test mode and a full run. To recreate the original training clip
selection, use `recreate_clips.py`.

The sampling scheme is:

1. For source duration `d` in seconds, use `floor(d / 5)` candidates when `d <= 25`,
   `int(5 + 10 / 575 * (d - 25))` when `25 < d <= 600`, and 15 when `d > 600`.
   Sources shorter than five seconds produce no candidates. There is no start or
   end cutoff.
2. Divide the duration into that many equal sections. In each section, choose an
   integer offset uniformly from `0` through `int(section_duration) - 5`, inclusive.
   Extract five seconds from `section_start + offset`.
3. Transpose portrait sources with `transpose=0`. With equal probability, resize
   to cover either 960×540 or 1080×1080, preserving aspect ratio and rounding scaled
   lengths up to an even integer after truncation. Center crop to 960×540 with
   Lanczos scaling, and output 8-bit `yuv420p` Y4M.
4. Measure temporal complexity using two temporary x264 encodes at CRF 28, with
   `scenecut=0:bframes=0` and GOP settings `-g 1` and `-g -1`. Exclude the first
   frame and average the per-frame ratio of the second encode's frame size to the
   first encode's frame size. Reject clips below 0.075 without drawing replacements.
   This step requires CPU time and temporary disk space.

Both generation scripts produce raw ffmpeg Y4Ms without custom metadata
injection. The checksum manifest applies to the source MP4 files.

Both generation scripts support `--dry-run` to print extraction commands and
`--overwrite` to replace existing clips. Without `--overwrite`, any conflicting
output name stops the run before extraction. Outputs are staged and moved into
place after successful extraction (and, for sampling, acceptance). When sampling
with `--overwrite`, a newly rejected candidate removes an existing clip with that
name. Extraction failures stop the run; rerun into a fresh target or explicitly
use `--overwrite` after resolving the error. Existing clips are not silently
skipped, and successful earlier outputs remain available after an error.

Use `--ffmpeg /path/to/ffmpeg` and, for sampling,
`--ffprobe /path/to/ffprobe` to select executables. These options accept a single
executable path, not a shell command. If your installation requires a container,
provide executable wrapper scripts that invoke the container and forward all
arguments with `"$@"`.

## Generating smOLiV

Start with the original 960×540 OLiV training Y4Ms. If you have source MP4s,
first follow [Recreating the original clips](#recreating-the-original-clips).
Run from `src/`. The project installs NumPy for the smOLiV downsampler.

```bash
uv run python recreate_smoliv.py /path/to/oliv-clips /path/to/smoliv
uv run python recreate_smoliv.py /path/to/test-clips /path/to/test-smoliv --test B5OHf79xu4I
```

The [saved selections](manifest/smoliv_selections.csv) give six zero-based start
frames per clip. Each row identifies `clip<clip_index>_<video_id>.y4m`.
Columns `start_0` and `start_1` hold the original two selections and `start_2` through `start_5` the four
additional selections. Each output, `<clip_stem>_smoliv_<index>.y4m`, contains
seven consecutive frames at the source frame rate. A full run produces 282,156
uncompressed Y4Ms (about 364 GB). Test mode writes all six windows for each
training clip of the requested video ID. Use `--dry-run` to list windows and
check input availability and output conflicts. Use `--overwrite` to replace
existing outputs after staging each complete file.

The generator halves each native Y, U and V plane with antialiased bicubic
interpolation, rounds ties to even and clamps to 8 bits. It trims eight top
and six bottom luma rows (four and three for chroma), producing 480×256 YUV420.
The compact Y4M header retains the source frame rate, interlace mode, pixel aspect
ratio, chroma type and colour range when present.

Run the automated checks from `src/`:

```bash
uv run python -m unittest discover -s tests -v
```

## Dataset examples and complexity

The contact sheet shows representative OLiV frames. Spatial coding complexity
increases from left to right, and temporal coding complexity increases from
bottom to top.

![Contact sheet of representative OLiV frames arranged by spatial and temporal coding complexity](assets/oliv-contact-sheet.jpg)

The MSU complexity scatter plot compares spatial and temporal coding complexity
for OLiV, Vimeo90K triplets, and OpenVidHD.

![MSU spatial and temporal coding complexity of OLiV, Vimeo90K triplets, and OpenVidHD](assets/oliv-msu-complexity.png)

## How to cite

If you use OLiV in your research, please use the following citation.

```bibtex
@misc{oliv,
  author = {Abbasi, Bilal and Caton, Evan and Bancroft, Robbie},
  title  = {{OLiV}: Open License Video Dataset},
  url    = {https://github.com/InterDigitalInc/oliv},
  note   = {Dataset manifests and processing tools}
}
```
