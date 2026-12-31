"""Motion, expression, integrity and memory regressions for face fidelity."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from tools import (
    enhance,
    local_cut,
    video_batch,
    video_checks,
    video_continuity,
    video_strategy,
)
from tools import face_fidelity as faces
from tools import face_sources as sources

BOX = [0.25, 0.25, 0.75, 0.75]


def subject(blink=False, mouth=True):
    pic = Image.new("RGB", (128, 128), "#333355")
    d = ImageDraw.Draw(pic)
    d.ellipse((32, 32, 95, 95), fill="#edc88c", outline="#543929", width=3)
    for x in (48, 78):
        if blink:
            d.line((x - 5, 56, x + 5, 56), fill="#322628", width=2)
        else:
            d.ellipse((x - 4, 51, x + 5, 61), fill="#322628")
    if mouth:
        d.line((55, 76, 73, 76), fill="#431f24", width=3)
    return pic


def policy(box=BOX):
    return {"boxes": [box], "minimum": 40, "required": True}


def trial(frames):
    data = {}
    r = faces.Review(subject(), (128, 128), policy(), data)
    for i, im in enumerate(frames):
        r.process(im, i)
    r.finish()
    return data


class Faces(unittest.TestCase):
    def test_bounds_fit_and_no_offscreen_clamp(self):
        for bad in ([0.3, 0, 0.1, 1], [float("nan"), 0, 1, 1], [0, 0, 1, 2]):
            with self.assertRaises(ValueError):
                video_checks.validate({"faces": policy(bad)})
        p = policy([0.48, 0.38, 0.52, 0.48])
        self.assertEqual(
            sources.project(p["boxes"], (2048, 1024), (640, 320))[0]["pixels"], 26
        )
        with self.assertRaisesRegex(ValueError, "26 px"):
            sources.inspect_size(p, (2048, 1024), (640, 320))
        with self.assertRaisesRegex(ValueError, "cut"):
            sources.inspect_size(policy([0, 0, 0.2, 0.2]), (1080, 1920), (640, 320))

    def test_closer_keeps_aspect_and_changes_only_opt_in(self):
        cover = subject().resize((512, 512))
        small = [0.45, 0.45, 0.53, 0.53]
        cropped, rect = sources.closer(cover, small)
        self.assertEqual(cropped.size, (256, 256))
        self.assertAlmostEqual(rect[2] - rect[0], 0.16)
        self.assertEqual(cover.size, (512, 512))
        self.assertIs(sources.closer(cover, BOX)[0], cover)

    def test_temporal_blink_and_light(self):
        sample = trial(
            [subject()] * 4
            + [subject(True)] * 2
            + [ImageEnhance.Brightness(subject()).enhance(0.8)] * 8
        )
        self.assertFalse(sample["events"], sample)
        self.assertEqual(sample["faces"][0]["tracked"], 14)

    def test_loss_and_retry(self):
        sample = trial([subject()] * 4 + [subject(mouth=False)] * 9)
        self.assertIn("face_feature_loss:1", sample["events"])
        self.assertEqual(video_strategy.corrections(sample["events"]), ["face"])

    def test_unilateral_loss_and_blink(self):
        missing = subject()
        ImageDraw.Draw(missing).rectangle((43, 51, 53, 61), fill="#edc88c")
        self.assertFalse(trial([subject(), missing, missing, subject()])["events"])
        sample = trial([subject()] * 3 + [missing] * 7)
        self.assertIn("face_feature_loss:1", sample["events"])

    def test_no_second_static_face_layer(self):
        review = faces.Review(subject(), (128, 128), policy(), {})
        texture = Image.new("L", (256, 256), 133)
        review.exclude_static_texture(texture)
        self.assertEqual(texture.crop((64, 64, 192, 192)).getextrema(), (128, 128))
        self.assertEqual(texture.getpixel((45, 80)), 133)

    def test_low_confidence_cannot_replace_or_paste(self):
        data = {}
        image = subject().resize((400, 400))
        r = faces.Review(image, (128, 128), policy(), data)
        out = Image.new("RGB", (384, 384), "red")
        before = out.tobytes()
        for n in range(6):
            r.process(Image.new("RGB", (128, 128)), n, out)
        r.finish()
        self.assertIn("face_untracked:1", data["events"])
        self.assertEqual(before, out.tobytes())

    def test_native_tracks_separate_people(self):
        def pair(dx):
            p = Image.new("RGB", (256, 128))
            p.paste(subject(), (dx, 0))
            p.paste(subject(), (128, 0))
            return p

        data = {}
        p = policy()
        p["boxes"] = [[0.125, 0.25, 0.375, 0.75], [0.625, 0.25, 0.875, 0.75]]
        r = faces.Review(pair(0), (256, 128), p, data)
        for i in range(10):
            boxes = r.process(pair(i), i)
            self.assertEqual(boxes[0][0], 32 + i)
            self.assertEqual(boxes[1][0], 160)
        self.assertFalse(data["events"])

    def test_residual_only_on_agreeing_contours(self):
        original = subject().resize((512, 512), Image.Resampling.NEAREST)
        frame = subject(blink=True)
        result = frame.resize((384, 384))
        baseline = np.array(result, dtype=np.int16)
        data = {}
        r = faces.Review(original, frame.size, policy(), data)
        r.process(frame, 0, result)
        delta = np.abs(np.array(result) - baseline)
        self.assertLessEqual(delta.max(), 10)
        self.assertFalse(delta[:96].any())
        self.assertFalse(delta[155:160, 144:150].any())
        self.assertTrue(delta.any())

    def test_unsupported_detector_and_missing_required(self):
        args = SimpleNamespace(
            faces="required", face_boxes={}, style="anime", face_min_px=40
        )
        with patch.object(sources, "detect", return_value=[]):
            entry = {}
            self.assertIsNone(
                faces.begin(args, 1, subject(), None, {"start": 8}, entry)
            )
            self.assertEqual(
                entry["face_review"]["events"]["face_unverified"]["first_frame"], 8
            )
        args.face_boxes[1] = [BOX]
        with patch.object(sources, "detect", side_effect=AssertionError):
            self.assertEqual(sources.policy_for(args, 1, subject())[1], "manual")

    def test_model_download_requires_checksum(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, STUDIO_ENHANCE_ROOT=folder),
            patch.object(sources, "urlopen") as net,
        ):
            self.assertIsNone(sources.anime_detector())
            self.assertFalse(net.called)
            resp = net.return_value.__enter__.return_value
            resp.geturl.return_value = "https://example.org"
            resp.read.return_value = b"garbage"
            with self.assertRaisesRegex(ValueError, "Invalid anime"):
                sources.anime_detector(True)
            self.assertFalse(list(Path(folder).iterdir()))

    def test_encoder_loss_uses_shot_timeline(self):
        entry = {
            "id": "two",
            "face_review": {
                "start": 49,
                "positions": [[(32, 32, 96, 96)]] * 6,
                "faces": [{}],
            },
        }
        events = {}
        with tempfile.TemporaryDirectory() as folder:
            review = faces.Encoded(entry, events, Path(folder) / "master.mp4", 2)
            for i in range(49, 55):
                review.check(
                    i, subject(), subject().filter(ImageFilter.GaussianBlur(5))
                )
            review.save()
            self.assertTrue((Path(folder) / "face-2-1.png").is_file())
            self.assertEqual(events["face_encoded_change:1_two"]["first_frame"], 51)

    def test_native_take_flags_lost_mouth(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for i in range(12):
                sample = subject(mouth=i < 4)
                ImageDraw.Draw(sample).rectangle(
                    (i * 2, 0, i * 2 + 12, 10), fill="orange"
                )
                sample.save(root / f"{i:02}.png")
            local_cut.run(
                "ffmpeg",
                "-nostdin",
                "-framerate",
                "24",
                "-i",
                root / "%02d.png",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "14",
                root / "clip.mp4",
            )
            report = video_continuity.examine(
                root / "clip.mp4", reference=root / "00.png", checks={"faces": policy()}
            )
            self.assertFalse(report["passed"])
            self.assertIn("face_feature_loss:1", report["events"])

    def test_export_without_detection_cannot_claim_regional_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            local_cut.run(
                "ffmpeg",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=128x128:r=24",
                "-frames:v",
                "4",
                root / "clip.mp4",
            )
            with patch.object(sources, "detect", return_value=[]):
                status = enhance.main(
                    [
                        str(root / "clip.mp4"),
                        "--faces",
                        "required",
                        "--upscaler",
                        "lanczos",
                        "--out",
                        str(root / "out"),
                    ]
                )
            self.assertEqual(status, 2)
            self.assertIn(
                "face_unverified_shot-001",
                video_batch.read(root / "out" / "cinema.json")["events"],
            )

    def test_resolution_respects_low_memory(self):
        from tools import production

        pin = {
            "size": [512, 320],
            "backend": "ltx",
            "bits": 4,
            "system": {"memory_gib": 16, "device": "cuda", "vram_mib": 4096},
            "sha256": "abc",
            "model": "test",
        }
        small = policy([0.45, 0.2, 0.5, 0.27])
        renderer = SimpleNamespace(
            production_frames=49, face_targets=[(small, (1280, 800))]
        )
        with self.assertRaisesRegex(ValueError, "No eligible"):
            production.measured_size(
                renderer,
                pin,
                {"budget_mib": 16384, "required_mib": 7168, "cuda_free_mib": 3600},
            )
        self.assertEqual(pin["size"], [512, 320])

    def test_eligible_size_must_be_measured(self):
        from tools import production

        pin = {
            "size": [512, 320],
            "backend": "mlx-native",
            "bits": 4,
            "system": {"memory_gib": 16, "device": "mps"},
            "sha256": "abc",
            "model": "test",
        }
        with tempfile.TemporaryDirectory() as folder:
            # 640 -> 36px, 768 -> 43px. Only the larger trial can meet this request.
            small = policy([0.4, 0.2, 0.457, 0.31])
            live = {"budget_mib": 12700, "required_mib": 7168}
            renderer = SimpleNamespace(
                production_frames=49,
                face_targets=[(small, (1280, 768))],
                ready=SimpleNamespace(ROOT=Path(folder)),
                calibrate=False,
            )
            with self.assertRaisesRegex(ValueError, "benchmark"):
                production.measured_size(renderer, pin, live)
            key = video_batch.fingerprint(
                {
                    "version": 1,
                    "system": pin["system"],
                    "sha": pin["sha256"],
                    "base": pin["size"],
                    "max_frames": 49,
                    "role": "image-to-video",
                    "bits": 4,
                    "precision": None,
                }
            )
            video_batch.write(
                Path(folder) / (".production-size-" + key + ".json"),
                {"key": key, "verified": True, "size": [768, 448]},
            )
            self.assertEqual(production.measured_size(renderer, pin, live), [768, 448])

    def test_context_tile_and_clipping(self):
        class Engine:
            halo = 5

            def __init__(self):
                self.seen = []

            def __call__(self, tile):
                self.seen.append(tile.size)
                return tile.resize((tile.width * 4, tile.height * 4))

        engine = Engine()
        r = faces.Review(subject(), subject().size, policy(), {})
        result = subject().resize((384, 384))
        original = np.array(result)
        r.process(subject(), 0, result, engine)
        self.assertEqual(engine.seen, [(74, 74)])
        self.assertFalse((original[:96] != np.array(result)[:96]).any())
        self.assertEqual(r.tracks[0].record["neural_frames"], 1)

    def test_hold_overlapping_faces(self):
        p = policy()
        p["boxes"].append(BOX)
        r = faces.Review(subject(), subject().size, p, {})
        self.assertEqual(r.process(subject(), 0), [None, None])
        self.assertIn("face_overlap", r.events)

    def test_saved_reference_integrity(self):
        from tools.video_characters import digest

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "edit").mkdir()
            art = root / "opening.png"
            subject().save(art)
            video_batch.write(
                root / "storyboard.json", {"style": "general", "shots": [{"id": "one"}]}
            )
            video_batch.write(
                root / "plan.json", {"shots": [{"id": "one", "image": art.name}]}
            )
            video_batch.write(
                root / "hybrid.json",
                {"shots": [{"id": "one", "reference_sha256": digest(art)}]},
            )
            subject(blink=True).save(art)
            args = SimpleNamespace(source=root, reference=None, style=None)
            with (
                patch.object(
                    enhance.cine_edit,
                    "existing",
                    return_value=(None, {"shots": [{"id": "one"}]}),
                ),
                self.assertRaisesRegex(ValueError, "reference changed"),
            ):
                enhance.inputs(args)

    def test_small_face_in_an_upsampled_shot(self):
        args = SimpleNamespace(
            faces="auto", face_boxes={1: [BOX]}, style="general", face_min_px=40
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "still.png"
            subject().save(path)
            entry = {}
            review = faces.begin(
                args, 1, subject(), path, {"start": 6, "size": [64, 64]}, entry
            )
            self.assertIn("32 pixels", review.data["warnings"][0])

    def test_imported_automatic_projection(self):
        args = SimpleNamespace(
            faces="required",
            face_box=[],
            style="general",
            face_min_px=40,
            face_framing="preserve",
        )
        sources.configure(args, 1)
        with (
            patch.object(sources, "detect", return_value=[BOX]),
            patch.object(sources.video_reference, "frame", return_value=subject()),
        ):
            sources.prepare(args, Path("."), {"shots": [{"clip": "clip.mp4"}]}, [{}])
        image = Image.new("RGB", (256, 128))
        image.paste(subject(), (64, 0))
        review = faces.begin(args, 1, image, None, {"start": 0, "size": [64, 64]}, {})
        self.assertEqual(review.data["method"], "automatic")
        self.assertEqual(review.tracks[0].rect, (96, 32, 160, 96))
        self.assertIn("32 pixels", review.data["warnings"][0])

    def test_generic_art_preparation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            art = root / "original.png"
            subject().resize((512, 512)).save(art)
            plan = {"shots": [{"image": art.name}]}
            rows = [{"id": "portrait"}]
            args = SimpleNamespace(
                faces="required",
                face_boxes={1: [[0.45, 0.1, 0.52, 0.18]]},
                style="general",
                face_min_px=40,
                face_framing="closer",
                overlay=[],
                walk_bounds={},
            )
            sources.prepare(args, root, plan, rows)
            self.assertEqual(plan["shots"][0]["image"], "portrait-close.png")
            self.assertTrue(art.exists())
            self.assertNotEqual(
                rows[0]["reference_sha256"], rows[0]["uncropped_sha256"]
            )
            self.assertEqual(
                plan["shots"][0]["checks"]["faces"]["boxes"], args.face_boxes[1]
            )
