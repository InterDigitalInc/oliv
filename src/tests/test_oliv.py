import contextlib
import csv
import hashlib
import io
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import oliv_common
import recreate_clips
import sample_training_clips as sampling
import verify_source_videos as verification


def run_cli(module, *arguments):
    stdout, stderr = io.StringIO(), io.StringIO()
    with (patch.object(sys, "argv", [module.__file__, *map(str, arguments)]),
          contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr)):
        try:
            module.cli(module.main)
        except SystemExit as error:
            if isinstance(error.code, str):
                print(error.code, file=sys.stderr)
                status = 1
            else:
                status = error.code or 0
        else:
            status = 0
    return status, stdout.getvalue(), stderr.getvalue()


class ManifestTests(unittest.TestCase):
    def test_release_manifests_agree(self):
        clips = recreate_clips.load_clips()
        checksums = oliv_common.read_csv(
            oliv_common.MANIFEST_DIR / "source_video_checksums.csv", {"video_id", "checksum"}
        )
        descriptions = sampling.load_descriptions()
        self.assertEqual(len(clips), 47026)
        self.assertEqual(len(checksums), 7887)
        self.assertEqual({clip.video_id for clip in clips}, {row["video_id"] for row in checksums})
        self.assertEqual(set(descriptions), {row["video_id"] for row in checksums})
        self.assertEqual(len({clip.name for clip in clips}), len(clips))

    def test_first_published_command(self):
        clip = recreate_clips.load_clips()[0]
        self.assertEqual(clip.video_id, "B5OHf79xu4I")
        self.assertEqual(clip.name, "clip1_B5OHf79xu4I.y4m")
        self.assertEqual(clip.start, "11.0")
        self.assertEqual(clip.duration, "5")
        self.assertEqual(clip.video_filter, "scale=960:540:flags=lanczos,crop=960:540:0:0")

    def test_command_document_has_no_absolute_paths(self):
        text = (oliv_common.MANIFEST_DIR / "clip_commands.txt").read_text()
        self.assertNotIn(" /", text)
        self.assertNotIn("'/", text)
        self.assertNotIn('"/', text)


class ChecksumTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.manifests = self.root / "manifest"
        self.manifests.mkdir()
        self.data = {"aaaaaaaaaaa": b"a" * (1024 * 1024 + 17), "bbbbbbbbbbb": b"second source"}
        for identifier, data in self.data.items():
            (self.sources / f"{identifier}.mp4").write_bytes(data)
        with (self.manifests / "source_video_checksums.csv").open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["video_id", "checksum"])
            writer.writerows((key, hashlib.sha256(value).hexdigest()) for key, value in self.data.items())

    def invoke(self, *arguments):
        with patch.object(verification, "MANIFEST_DIR", self.manifests):
            return run_cli(verification, self.sources, *arguments)

    def test_valid_sources(self):
        status, stdout, stderr = self.invoke()
        self.assertEqual(status, 0)
        self.assertIn("2 correct", stdout)
        self.assertEqual(stderr, "")

    def test_extra_mp4_stops_verification_before_hashing(self):
        (self.sources / "xxxxxxxxxxx.mp4").write_bytes(b"extra")
        with patch.object(verification, "sha256") as digest:
            status, stdout, stderr = self.invoke()
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("outside the OLiV source manifest: xxxxxxxxxxx.mp4", stderr)
        digest.assert_not_called()

    def test_reports_missing_and_mismatched_sources_together(self):
        (self.sources / "aaaaaaaaaaa.mp4").unlink()
        (self.sources / "bbbbbbbbbbb.mp4").write_bytes(b"corrupted")
        status, stdout, stderr = self.invoke()
        self.assertEqual(status, 1)
        self.assertIn("1 missing, 1 mismatched", stdout)
        self.assertIn("MISSING aaaaaaaaaaa.mp4", stderr)
        self.assertIn("MISMATCH bbbbbbbbbbb.mp4: expected", stderr)

    def test_test_mode_selects_the_requested_source(self):
        (self.sources / "aaaaaaaaaaa.mp4").unlink()
        status, stdout, stderr = self.invoke("--test", "bbbbbbbbbbb")
        self.assertEqual(status, 0)
        self.assertIn("OK bbbbbbbbbbb.mp4", stdout)
        self.assertIn("Checked 1 source(s)", stdout)
        self.assertEqual(stderr, "")

    def test_unknown_test_id_fails(self):
        status, _, stderr = self.invoke("--test", "xxxxxxxxxxx")
        self.assertEqual(status, 2)
        self.assertIn("not in the OLiV checksum manifest", stderr)


class SourceDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.target = self.root / "clips"
        self.identifier = "z832IQR3SKQ"
        (self.sources / f"{self.identifier}.mp4").write_bytes(b"source")

    def test_all_scripts_reject_non_oliv_mp4s_in_full_and_test_modes(self):
        (self.sources / "aaaaaaaaaaa.mp4").write_bytes(b"not OLiV")
        for module in (verification, recreate_clips, sampling):
            for test in (False, True):
                with self.subTest(script=module.__name__, test=test):
                    arguments = [self.sources]
                    if module is not verification:
                        arguments.extend([self.target, "--dry-run"])
                    if test:
                        arguments.extend(["--test", self.identifier])
                    status, stdout, stderr = run_cli(module, *arguments)
                    self.assertEqual(status, 1)
                    self.assertEqual(stdout, "")
                    self.assertIn("outside the OLiV source manifest: aaaaaaaaaaa.mp4", stderr)
                    self.assertFalse(self.target.exists())

    def test_legacy_and_uppercase_mp4_names_are_rejected(self):
        for name in (f"0_{self.identifier}.mp4", f"{self.identifier}.MP4", "invalid.mp4"):
            with self.subTest(name=name):
                path = self.sources / name
                path.write_bytes(b"incorrect name")
                with self.assertRaisesRegex(ValueError, "outside the OLiV source manifest"):
                    oliv_common.reject_unknown_sources(self.sources, {self.identifier})
                path.unlink()

    def test_non_mp4_files_are_allowed(self):
        (self.sources / "notes.txt").write_text("notes")
        oliv_common.reject_unknown_sources(self.sources, {self.identifier})

    def test_full_generation_requires_all_oliv_sources(self):
        for module in (recreate_clips, sampling):
            with self.subTest(script=module.__name__):
                status, stdout, stderr = run_cli(module, self.sources, self.target, "--dry-run")
                self.assertEqual(status, 1)
                self.assertIn("Missing 7886 source video(s)", stderr)
                self.assertEqual(stdout, "")
                self.assertFalse(self.target.exists())

    def test_single_source_dry_run_uses_only_manifest_metadata(self):
        for module in (recreate_clips, sampling):
            with self.subTest(script=module.__name__):
                arguments = [self.sources, self.target, "--test", self.identifier, "--dry-run"]
                if module is sampling:
                    arguments.extend(["--ffprobe", "ffprobe-must-not-be-used"])
                status, stdout, stderr = run_cli(module, *arguments)
                self.assertEqual(status, 0, stderr)
                self.assertIn(f"{self.identifier}.mp4", stdout)
                self.assertIn(f"clip1_{self.identifier}.y4m", stdout)
                self.assertEqual(len(stdout.splitlines()), 1)
                self.assertEqual(stderr, "")
                self.assertFalse(self.target.exists())

    def test_sampling_rejects_unknown_test_id(self):
        status, stdout, stderr = run_cli(sampling, self.sources, self.target, "--test", "aaaaaaaaaaa")
        self.assertEqual(status, 2)
        self.assertIn("not in the OLiV source manifest", stderr)
        self.assertEqual(stdout, "")
        self.assertFalse(self.target.exists())


class SamplingTests(unittest.TestCase):
    def test_duration_boundaries(self):
        for duration, expected in [(0, 0), (4.99, 0), (5, 1), (24.9, 4), (25, 5),
                                   (25.01, 5), (82.5, 6), (599.99, 14), (600, 15), (900, 15)]:
            with self.subTest(duration=duration):
                self.assertEqual(sampling.number_of_samples(duration), expected)
        for duration in [-1, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                sampling.number_of_samples(duration)

    def test_transforms_cover_landscape_portrait_and_square(self):
        self.assertEqual(sampling.transform_filter(1920, 1080, False),
                         "scale=960:540:flags=lanczos,crop=960:540:0:0")
        self.assertEqual(sampling.transform_filter(1080, 1920, True),
                         "transpose=0,scale=1920:1080:flags=lanczos,crop=960:540:480:270")
        self.assertEqual(sampling.transform_filter(1080, 1080, True),
                         "scale=1080:1080:flags=lanczos,crop=960:540:60:270")
        self.assertEqual(sampling.transform_filter(1920, 1088, False),
                         "scale=960:544:flags=lanczos,crop=960:540:0:2")

    def test_candidate_starts_follow_the_original_draw_order(self):
        actual = sampling.plan_samples("aaaaaaaaaaa", 137, 1920, 1080, random.Random(0))
        self.assertEqual([sample.start for sample in actual], [12.0, 35.83333333333333,
                         61.666666666666664, 77.5, 102.33333333333333, 120.16666666666666])

    def test_section_limits_and_no_division_by_zero(self):
        self.assertEqual(sampling.plan_samples("aaaaaaaaaaa", 4.9, 1920, 1080, random.Random(0)), [])
        for duration in [5, 29.7, 137, 3600.25]:
            samples = sampling.plan_samples("aaaaaaaaaaa", duration, 1920, 1080, random.Random(0))
            section = duration / len(samples)
            for index, sample in enumerate(samples):
                self.assertGreaterEqual(sample.start, index * section)
                self.assertLessEqual(sample.start + 5, (index + 1) * section + 1e-9)

    def test_per_source_rng_is_stable_and_seeded(self):
        def plan(identifier, seed=0):
            return sampling.plan_samples(identifier, 600, 1920, 1080, sampling.source_rng(seed, identifier))
        first = plan("aaaaaaaaaaa")
        plan("bbbbbbbbbbb")
        self.assertEqual(first, plan("aaaaaaaaaaa"))
        self.assertNotEqual(first, plan("aaaaaaaaaaa", 1))

    def test_complexity_excludes_first_frame_and_averages_ratios(self):
        self.assertAlmostEqual(sampling.temporal_complexity_from_sizes([9999, 100, 200], [1, 10, 40]), 0.15)
        for iframe, pframe in [([], []), ([1], [1]), ([1, 2], [1]), ([1, 0], [1, 2])]:
            with self.assertRaises(ValueError):
                sampling.temporal_complexity_from_sizes(iframe, pframe)


class OutputSafetyTests(unittest.TestCase):
    def test_conflicting_outputs_are_preserved(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            target = root / "clip1_aaaaaaaaaaa.y4m"
            target.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                oliv_common.prepare_outputs(root / "sources", root, [target.name], overwrite=False, dry_run=False)
            self.assertEqual(target.read_bytes(), b"existing")

    def test_failed_ffmpeg_cleans_partial_output(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            target = root / "clip1_aaaaaaaaaaa.y4m"
            def fail(command):
                Path(command[-1]).write_bytes(b"partial")
                raise subprocess.CalledProcessError(1, command)
            with patch.object(oliv_common, "run_command", side_effect=fail):
                with self.assertRaises(subprocess.CalledProcessError):
                    oliv_common.extract_clip(["ffmpeg", str(target)], target)
            self.assertEqual(list(root.iterdir()), [])

    def test_empty_y4m_does_not_replace_existing_output(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            target = root / "clip1_aaaaaaaaaaa.y4m"
            target.write_bytes(b"existing")
            def empty_output(command):
                Path(command[-1]).write_bytes(b"YUV4MPEG2 W960 H540\n")
            with patch.object(oliv_common, "run_command", side_effect=empty_output):
                with self.assertRaises(ValueError):
                    oliv_common.extract_clip(["ffmpeg", str(target)], target)
            self.assertEqual(target.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
