![OLiV logo](assets/oliv_logo.png)

The Open License Video Dataset (OLiV) contains 47,026 five-second training clips
sampled from 7,887 YouTube videos. This repository provides the manifests and
tools to recreate the original clips or sample a new set. You supply the source
MP4s. The [source descriptions](manifest/source_videos_description.csv) list
the URL and YouTube format ID for each video.

You can also generate smOLiV from the original clips. It contains six
seven-frame sequences per clip, downsampled to 480×256.

## Quick start

Use Python 3.10 or later. To check the tools without any source videos,
run the tests from the repository root with [uv](https://docs.astral.sh/uv/).

```bash
cd src
uv run --locked python -m unittest discover -s tests -v
```

The remaining examples run from `src/`. If you have the dependencies installed,
you can replace `uv run python` with `python`.

### Clip options and storage

| What to generate | Inputs and tools | Output | Estimated output size |
| --- | --- | --- | --- |
| [Original OLiV clips](#recreating-the-original-clips) | 7,887 matching MP4s and `ffmpeg` | 47,026 five-second clips at 960×540 | 6.11 TB |
| [smOLiV](#generating-smoliv) | Original OLiV clips and NumPy | 282,156 seven-frame sequences at 480×256 | 364 GB extra |
| [A new sample](#sampling-a-new-set-of-training-clips) | The same MP4s, `ffmpeg` with `libx264` and `ffprobe` | Five-second clips at 960×540 that pass the complexity filter | 6.75 TB if all 51,622 candidates pass |

Keeping both OLiV and smOLiV takes about **6.47 TB**. These estimates use the
frame rates in the source descriptions and uncompressed 8-bit YUV 4:2:0
pixels. Allow additional space for the source MP4s, file headers and temporary
encodes when sampling.

To try a smaller run, [start with one video](#recreating-clips-from-one-video).

## Dataset examples and complexity

![Contact sheet of representative OLiV frames arranged by spatial and temporal coding complexity](assets/oliv-contact-sheet.jpg)

Spatial coding complexity increases from left to right in the contact sheet.
Temporal coding complexity increases from bottom to top.

<details>
<summary>Source videos in contact sheet order</summary>

Each link opens the video near the frame shown.

| Row | Column 1 | Column 2 | Column 3 | Column 4 | Column 5 |
| --- | --- | --- | --- | --- | --- |
| Top | [`EpzUjGhrXtw`](https://youtube.com/watch?v=EpzUjGhrXtw&t=210s) | [`n4zVrzvb4PA`](https://youtube.com/watch?v=n4zVrzvb4PA&t=131s) | [`SgSCoYzQkDA`](https://youtube.com/watch?v=SgSCoYzQkDA&t=43s) | [`fDXFhzdOZMg`](https://youtube.com/watch?v=fDXFhzdOZMg&t=15s) | [`1D6dXSByfXc`](https://youtube.com/watch?v=1D6dXSByfXc&t=1s) |
| Middle | [`ZuTXdygJJnE`](https://youtube.com/watch?v=ZuTXdygJJnE&t=4s) | [`2yqZa7fDubo`](https://youtube.com/watch?v=2yqZa7fDubo&t=71s) | [`Gn3aS_eBY-c`](https://youtube.com/watch?v=Gn3aS_eBY-c&t=339s) | [`QlTSgHs8BnM`](https://youtube.com/watch?v=QlTSgHs8BnM&t=630s) | [`RGt9xH_DM3M`](https://youtube.com/watch?v=RGt9xH_DM3M&t=73s) |
| Bottom | [`hf-dflSwpHc`](https://youtube.com/watch?v=hf-dflSwpHc&t=5s) | [`CoQGl_nhtPc`](https://youtube.com/watch?v=CoQGl_nhtPc&t=90s) | [`clw03TO7df0`](https://youtube.com/watch?v=clw03TO7df0&t=177s) | [`ZeecKkLS0iY`](https://youtube.com/watch?v=ZeecKkLS0iY&t=11s) | [`5-kbizegqWE`](https://youtube.com/watch?v=5-kbizegqWE&t=17s) |

</details>

## Recreating clips from one video

For a small test, use <https://youtube.com/watch?v=B5OHf79xu4I>. The source
descriptions list the video under `url` and the original encode under
`format_id` (137 for this video). Save that MP4 as `B5OHf79xu4I.mp4` in your
source directory. Verification checks the SHA-256 hash of the file, so even
another encode of the same video will give a different checksum.

From `src/`, verify the source, then recreate its clips if the checksum matches.

```bash
uv run python verify_source_videos.py /path/to/sources --test B5OHf79xu4I &&
  uv run python recreate_clips.py /path/to/sources /path/to/test-clips --test B5OHf79xu4I
```

The verifier reports `1 correct`. The output directory should then contain five
960×540 clips, `clip1_B5OHf79xu4I.y4m` through `clip5_B5OHf79xu4I.y4m`
(about 486 MB in total).

## Recreating the original clips

For the full dataset, put all 7,887 source MP4s in one directory and name each
file `<ID>.mp4`, where `<ID>` is the 11-character YouTube video ID. The MP4
tools reject unexpected MP4 filenames even when you use `--test`. For IDs
beginning with a hyphen, use the form `--test=-abcdefghij`.

```bash
uv run python verify_source_videos.py /path/to/sources &&
  uv run python recreate_clips.py /path/to/sources /path/to/oliv-clips
```

The verifier compares each file with the [source checksums](manifest/source_video_checksums.csv)
and reports missing, unreadable or mismatched files. Once the sources pass,
`recreate_clips.py` runs the [saved extraction commands](manifest/clip_commands.txt).
These already identify the clips retained by the temporal-complexity filter.
Use `--dry-run` to print the commands and `--overwrite` to replace existing
clips. By default, a conflicting filename stops the run before extraction.

## Sampling a new set of training clips

To draw a new set of clips from the same sources, use `sample_training_clips.py`.
This requires `ffprobe` and an `ffmpeg` build with the `libx264` encoder. Use
a separate output directory because the original and newly sampled clips have
the same naming convention.

```bash
uv run python sample_training_clips.py /path/to/sources /path/to/new-clips
```

The default seed is 0. Use `--seed 42`, for example, to draw a different set.
Each source has its own random sequence derived from the seed and its video ID,
so its sampling choices are the same in test mode and a full run.

Use `--dry-run` to see the candidate extraction commands. A full sampling pass
uses temporary disk space for two encodes per candidate and keeps only clips
that pass the temporal-complexity filter. If you use `--overwrite` and a
candidate fails the filter, the sampler removes any existing clip of that name.

## Generating smOLiV

Start with the original 960×540 OLiV training Y4Ms. Each clip gives six
sequences of seven frames at the source frame rate, downsampled to 480×256.
The full run needs about 364 GB in addition to the 6.11 TB for the original
clips. The downsampler uses NumPy, which `uv run` installs as a project
dependency.

To generate smOLiV for the five clips from the one-video example, run

```bash
uv run python recreate_smoliv.py /path/to/test-clips /path/to/test-smoliv --test B5OHf79xu4I
```

This writes 30 files (about 39 MB in total). For the full dataset, run

```bash
uv run python recreate_smoliv.py /path/to/oliv-clips /path/to/smoliv
```

Use `--dry-run` to list the frame windows and check for missing inputs or output
conflicts. Use `--overwrite` to replace existing files.

## Complexity comparison

The MSU complexity scatter plot compares spatial and temporal coding complexity
for OLiV, Vimeo90K triplets, and OpenVidHD.

![MSU spatial and temporal coding complexity of OLiV, Vimeo90K triplets, and OpenVidHD](assets/oliv-msu-complexity.png)

## Reproducibility details

### Sampling

The sampler uses the duration and resolution recorded in the source descriptions.

1. For source duration `d` in seconds, use `floor(d / 5)` candidates when `d <= 25`,
   `int(5 + 10 / 575 * (d - 25))` when `25 < d <= 600`, and 15 when `d > 600`.
   Sources shorter than five seconds produce no candidates. There is no start or
   end cutoff.
2. Divide the duration into that many equal sections. In each section, choose an
   integer offset uniformly from `0` through `int(section_duration) - 5`, inclusive.
   Extract five seconds from `section_start + offset`.
3. Transpose portrait sources with `transpose=0`. With equal probability, resize
   to cover either 960×540 or 1080×1080, preserving aspect ratio and rounding scaled
   lengths up to an even integer after truncation. Use Lanczos scaling, then
   center crop to 960×540 and output 8-bit `yuv420p` Y4M.
4. Measure temporal complexity using two temporary x264 encodes at CRF 28, with
   `scenecut=0:bframes=0` and GOP settings `-g 1` and `-g -1`. Use `ffprobe`
   to read the encoded frame sizes. Exclude the first frame and average the
   per-frame ratio of the second encode's frame size to the first encode's
   frame size. Reject clips below 0.075 without drawing replacements.

### smOLiV frame selection and downsampling

The [saved selections](manifest/smoliv_selections.csv) give six zero-based start
frames per clip. Each row identifies `clip<clip_index>_<video_id>.y4m`.
Columns `start_0` and `start_1` hold the original two selections and `start_2`
through `start_5` the four additional selections. Each sequence is written to
`<clip_stem>_smoliv_<index>.y4m`.

The generator halves each native Y, U and V plane with antialiased bicubic
interpolation, rounds ties to even and clamps to 8 bits. It trims eight top
and six bottom luma rows (four and three for chroma), producing 480×256 YUV420.
The compact Y4M header retains the source frame rate, interlace mode, pixel aspect
ratio, chroma type and colour range when present.

### Running the tools

The three MP4 scripts use only the Python standard library. The extraction and
sampling scripts write raw ffmpeg Y4Ms. Each completed clip stays in the output
directory if a later extraction fails. After resolving the error, rerun with a
fresh target directory or use `--overwrite`.

Use `--ffmpeg /path/to/ffmpeg` and, for sampling, `--ffprobe /path/to/ffprobe`
to select executables. If your installation requires a container, provide
executable wrapper scripts that forward all arguments with `"$@"`.

## Contributing

Before starting work, please open a GitHub issue or comment on an existing
one. Every pull request must link to the corresponding issue.
See the [contribution guide](CONTRIBUTING.md) for testing and review
requirements.

## Reporting issues

If a source video is unavailable or its license has changed, search the
issues for its 11-character YouTube ID. Follow the
[video reporting instructions](SECURITY.md#unavailable-videos-and-license-changes)
to update an existing issue or open a new one.

For security vulnerabilities, please use the
[private reporting process](SECURITY.md#security-vulnerabilities).

## License

The OLiV tools use the [BSD 3-Clause Clear License](LICENSE.txt).
For each source video, check the license on its YouTube page.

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
