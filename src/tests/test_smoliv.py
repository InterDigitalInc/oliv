import hashlib
import io
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

try:
    import recreate_smoliv as smoliv
    from smoliv_downsample import resize_frame
except ModuleNotFoundError as error:
    if error.name != "numpy":
        raise
    raise unittest.SkipTest("install the smoliv extra for reconstruction tests") from error
from oliv_common import Clip


class SmolivTests(unittest.TestCase):
    def test_reference_pixels(self):
        # SHA-256 of native Y/U/V from the frozen half_hr routine on the training PyTorch 2.9.1 CPU build.
        planes = []
        for height, width in [(540, 960), (270, 480), (270, 480)]:
            planes.append(bytes((x + 3 * y) % 256 for y in range(height) for x in range(width)))
        cases = [
            (b"".join(planes), "36f3adbde9d14a7adba4a364c1c37afc961f5d21215952fd75ef721f2e8e1c86"),
            (random.Random(7901).randbytes(smoliv.FRAME_BYTES),
             "eb8c369fd3451a8cdd840486ef02b1edbf438c7c73ea7d325fb8dce62a0ddaf1"),
        ]
        for payload, digest in cases:
            with self.subTest(digest=digest):
                frame = resize_frame(payload)
                self.assertEqual(hashlib.sha256(frame).hexdigest(), digest)

    def test_header_accepts_reordered_ffmpeg_fields(self):
        header = (b"YUV4MPEG2 C420jpeg XNEW=ignored H540 F30000:1001 W960 "
                  b"XYSCSS=420JPEG XCOLORRANGE=FULL\n")
        self.assertEqual(smoliv.output_header(header),
                         b"YUV4MPEG2 W480 H256 C420jpeg F30000:1001 XCOLORRANGE=FULL\n")

    def test_manifest_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "out"
            identifier = "B5OHf79xu4I"
            clip = Clip(identifier, f"clip1_{identifier}.y4m", "0", "5", "")
            source = root / clip.name
            header = (b"YUV4MPEG2 W960 H540 F25:1 Ip A1:1 C420mpeg2 XCOLORRANGE=LIMITED XYSCSS=420MPEG2 "
                      b"XCOLOR_PRIMARIES=BT.709 XTRANSFER_CHARACTERISTICS=BT.709 XCODEC=old\n")
            with source.open("wb") as stream:
                stream.write(header)
                for i in range(12):
                    stream.write(b"FRAME\n" + bytes([i]) * smoliv.FRAME_BYTES)
            manifest = root / "smoliv_selections.csv"
            columns = "video_id,clip_index,start_0,start_1,start_2,start_3,start_4,start_5\n"
            for row in ("", "../other,1,0,1,2,3,4,5", f"{identifier},2,0,1,2,3,4,5", f"{identifier},1,0,1,2,3,4,4",
                        f"{identifier},1,0,1,2,3,4,-1"):
                manifest.write_text(columns + row)
                with self.assertRaises(ValueError):
                    smoliv.load_selections(manifest, {clip.name})
            manifest.write_text(columns + f"{identifier},1,5,1,2,3,4,0\n")
            args = ["smoliv", str(root), str(target), "--test", identifier]
            with (patch.object(smoliv, "load_clips", return_value=[clip]),
                  patch.object(smoliv, "MANIFEST_DIR", root), redirect_stdout(io.StringIO())):
                with patch.object(sys, "argv", args + ["--dry-run"]):
                    smoliv.main()
                self.assertFalse(target.exists())
                with patch.object(sys, "argv", args):
                    smoliv.main()
                    with self.assertRaisesRegex(ValueError, "already exist"):
                        smoliv.main()
                self.assertEqual(len(list(target.iterdir())), 6)
                first = target / "clip1_B5OHf79xu4I_smoliv_0.y4m"
                saved = first.read_bytes()
                expected = b"YUV4MPEG2 W480 H256 F25:1 Ip A1:1 C420mpeg2 XCOLORRANGE=LIMITED\n"
                self.assertEqual(saved, expected + b"".join(
                    b"FRAME\n" + bytes([i]) * (480 * 256 * 3 // 2) for i in range(5, 12)))
                with source.open("rb+") as stream:
                    stream.seek(-1, 2)
                    stream.truncate()
                with patch.object(sys, "argv", args + ["--overwrite"]):
                    with self.assertRaisesRegex(ValueError, "truncated frame 11"):
                        smoliv.main()
                self.assertEqual(first.read_bytes(), saved)

    def test_public_inventory(self):
        inventory = {c.name for c in smoliv.load_clips()}
        selections = smoliv.load_selections(smoliv.MANIFEST_DIR / "smoliv_selections.csv", inventory)
        self.assertEqual(len(selections), 47026)
        self.assertEqual(selections["clip10_--K6zhadSRU.y4m"], (221, 21, 247, 7, 4, 122))
