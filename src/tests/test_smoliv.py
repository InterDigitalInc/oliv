import hashlib
import io
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import recreate_smoliv
from oliv_common import Clip
from smoliv_downsample import resize_frame


COLUMNS = "video_id,clip_index,start_0,start_1,start_2,start_3,start_4,start_5\n"


class ManifestTests(unittest.TestCase):
    def test_public_inventory(self):
        inventory = {c.name for c in recreate_smoliv.load_clips()}
        selections = recreate_smoliv.load_selections(recreate_smoliv.MANIFEST_DIR / "smoliv_selections.csv", inventory)
        self.assertEqual(len(selections), 47026)
        self.assertEqual(selections["clip10_--K6zhadSRU.y4m"], (221, 21, 247, 7, 4, 122))

    def test_invalid_selections(self):
        inventory = {"clip1_B5OHf79xu4I.y4m"}
        rows = {
            "missing clip": "",
            "invalid video ID": "../other,1,0,1,2,3,4,5",
            "unknown clip index": "B5OHf79xu4I,2,0,1,2,3,4,5",
            "repeated start": "B5OHf79xu4I,1,0,1,2,3,4,4",
            "negative start": "B5OHf79xu4I,1,0,1,2,3,4,-1",
        }
        with tempfile.TemporaryDirectory() as scratch:
            manifest = Path(scratch) / "selections.csv"
            for case, row in rows.items():
                with self.subTest(case=case):
                    manifest.write_text(COLUMNS + row)
                    with self.assertRaises(ValueError):
                        recreate_smoliv.load_selections(manifest, inventory)


class FrameTests(unittest.TestCase):
    def test_reference_pixels(self):
        # SHA-256 of native Y/U/V from the frozen half_hr routine on the training PyTorch 2.9.1 CPU build.
        planes = []
        for height, width in [(540, 960), (270, 480), (270, 480)]:
            planes.append(bytes((x + 3 * y) % 256 for y in range(height) for x in range(width)))
        cases = [
            (b"".join(planes), "36f3adbde9d14a7adba4a364c1c37afc961f5d21215952fd75ef721f2e8e1c86"),
            (random.Random(7901).randbytes(recreate_smoliv.FRAME_BYTES),
             "eb8c369fd3451a8cdd840486ef02b1edbf438c7c73ea7d325fb8dce62a0ddaf1"),
        ]
        for payload, digest in cases:
            with self.subTest(digest=digest):
                frame = resize_frame(payload)
                self.assertEqual(hashlib.sha256(frame).hexdigest(), digest)

    def test_header_accepts_reordered_ffmpeg_fields(self):
        header = (b"YUV4MPEG2 C420jpeg XNEW=ignored H540 F30000:1001 W960 "
                  b"XYSCSS=420JPEG XCOLORRANGE=FULL\n")
        self.assertEqual(recreate_smoliv.output_header(header),
                         b"YUV4MPEG2 W480 H256 C420jpeg F30000:1001 XCOLORRANGE=FULL\n")


class GenerationTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.target = self.root / "out"
        self.clip = Clip("B5OHf79xu4I", "clip1_B5OHf79xu4I.y4m", "0", "5", "")
        self.source = self.root / self.clip.name
        self.first = self.target / "clip1_B5OHf79xu4I_smoliv_0.y4m"
        (self.root / "smoliv_selections.csv").write_text(COLUMNS + "B5OHf79xu4I,1,5,1,2,3,4,0\n")
        with self.source.open("wb") as stream:
            stream.write(b"YUV4MPEG2 W960 H540 F25:1 Ip A1:1 C420mpeg2 XCOLORRANGE=LIMITED "
                         b"XYSCSS=420MPEG2 XCOLOR_PRIMARIES=BT.709 XTRANSFER_CHARACTERISTICS=BT.709 XCODEC=old\n")
            for i in range(12):
                stream.write(b"FRAME\n" + bytes([i]) * recreate_smoliv.FRAME_BYTES)

    def invoke(self, *options):
        args = ["recreate_smoliv.py", str(self.root), str(self.target), "--test", self.clip.video_id, *options]
        with (patch.object(recreate_smoliv, "load_clips", return_value=[self.clip]),
              patch.object(recreate_smoliv, "MANIFEST_DIR", self.root),
              patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as stdout):
            recreate_smoliv.main()
        return stdout.getvalue()

    def test_dry_run_lists_windows_without_creating_outputs(self):
        output = self.invoke("--dry-run")
        self.assertEqual(len(output.splitlines()), 6)
        self.assertIn(f"{self.clip.name} frames 5..11 -> {self.first}", output)
        self.assertFalse(self.target.exists())

    def test_creates_six_windows_with_selected_frames(self):
        self.invoke()
        self.assertEqual(len(list(self.target.iterdir())), 6)
        header = b"YUV4MPEG2 W480 H256 F25:1 Ip A1:1 C420mpeg2 XCOLORRANGE=LIMITED\n"
        frames = b"".join(b"FRAME\n" + bytes([i]) * (480 * 256 * 3 // 2) for i in range(5, 12))
        self.assertEqual(self.first.read_bytes(), header + frames)

    def test_existing_output_requires_overwrite(self):
        self.target.mkdir()
        self.first.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "already exist"):
            self.invoke()
        self.assertEqual(self.first.read_bytes(), b"existing")

    def test_truncated_source_preserves_existing_output(self):
        self.target.mkdir()
        self.first.write_bytes(b"existing")
        with self.source.open("rb+") as stream:
            stream.truncate(self.source.stat().st_size - 1)
        with self.assertRaisesRegex(ValueError, "truncated frame 11"):
            self.invoke("--overwrite")
        self.assertEqual(self.first.read_bytes(), b"existing")
