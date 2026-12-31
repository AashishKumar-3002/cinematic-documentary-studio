"""Real offline media fixtures for the reference workflow. No model downloads."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from tools import ltx_pin, video_reference as ref


def picture(x=10, colour="red", background="navy"):
    img = Image.new("RGB", (160, 96), background)
    ImageDraw.Draw(img).rectangle((x, 15, x+45, 80), fill=colour)
    return img


def movie(path, images):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "160x96", "-r", "24", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(path)], input=b"".join(im.tobytes() for im in images), check=True)
    return path


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / "subject.png"
        picture().save(self.image)


class Reference(Files):
    def test_first_frame(self):
        clip = movie(self.root/"test.mp4", [picture(10+i) for i in range(9)])
        self.assertTrue(ref.validate(self.image, clip)["verified"])
        picture(110).save(self.image)
        self.assertFalse(ref.validate(self.image, clip)["verified"])
        self.assertEqual(ref.still(self.image, (96,64)).size, (96,64))
        Image.new("RGBA", (160,96)).save(self.image)
        with self.assertRaises(ValueError):
            ref.still(self.image)

    def test_pin_requires_visual_evidence(self):
        role = "image-to-video"
        system = dict(device="mps")
        take = dict(model="test", device="mps", role=role, steps=8, chunk=9, first="img.png")
        receipt = dict(job=dict(take=take, size=[320,192], frames=9), device="mps",
                       model=dict(name="test",sha256="test-sha"))
        row = dict(role=role, exit_code=0, stream={"nb_read_frames":"9"}, seconds=10)
        with self.assertRaises(ValueError):
            ltx_pin.save(self.root, row, receipt, system)
        row["conditioning"] = dict(verified=True)
        ltx_pin.save(self.root, row, receipt, system)
        with patch.object(ltx_pin, "runtime", return_value=system):
            self.assertEqual(ltx_pin.resolve(self.root, dict(role=role))[1], "test-sha")


class Keyframes(Files):
    def test_selection_and_manual_time(self):
        from tools.video_keyframes import create
        clip = movie(self.root/"input.mp4", [Image.new("RGB",(160,96))]*6 + [picture()]*18)
        chosen = create(self.root/"best", video=clip)
        self.assertGreater(ref.thumbnail(ref.still(chosen)).std(), 10)
        manual = create(self.root/"manual", video=clip, at=0)
        self.assertLess(ref.thumbnail(ref.still(manual)).std(), 2)
        with self.assertRaises(FileExistsError):
            create(self.root/"manual", video=clip)
        with self.assertRaises(ValueError):
            create(self.root/"bad", video=clip, at=-1)

    def test_prompt_draft(self):
        from tools.video_keyframes import create
        from unittest.mock import Mock
        renderer = Mock()
        renderer.draw.return_value = movie(self.root/"new.mp4", [picture()]*9)
        self.assertTrue(create(self.root/"art", prompt="a square", renderer=renderer).is_file())
        renderer.draw.assert_called_once_with(self.root/"art/draft", "cinematic", "a square", seed=0)


class Characters(Files):
    def test_copy_integrity_and_versioning(self):
        from tools import video_characters as assets
        data = assets.register(self.root, "ember", self.image, "red", [.05,.1,.5,.9])
        self.image.unlink()
        self.assertEqual(assets.list_all(self.root), [data])
        with self.assertRaisesRegex(ValueError, "already"):
            assets.register(self.root, "ember", self.image)
        _, path = assets.load(self.root, "ember")
        picture(72).save(path)
        with self.assertRaisesRegex(ValueError, "Changed"):
            assets.load(self.root, "ember")

    def test_bad_ids_and_regions(self):
        from tools import video_characters as assets
        for name in ["../user", "a/b", "aux", "NUL", ".hidden", "a\\b", ""]:
            with self.assertRaises(ValueError):
                assets.register(self.root, name, self.image)
        with self.assertRaises(ValueError):
            assets.register(self.root, "ember", self.image, region=[0,.5,1,.2])
        self.assertEqual(assets.list_all(self.root), [])


class Style(Files):
    def test_consistent_palette(self):
        from tools import video_direction as vd
        a = vd.prepare("scene one", style="anime", look=self.image)
        b = vd.prepare("scene two", style="anime", look=self.image)
        self.assertEqual(a["palette"], b["palette"])
        self.assertIn("#ff0000", a["prompt"])
        self.assertIn("cel shadows", b["prompt"])
        self.assertEqual(vd.colour_error(a["colour_profile"], ref.thumbnail(picture())), 0)
        self.assertGreater(vd.colour_error(a["colour_profile"], ref.thumbnail(picture(background="white"))), 40)
        with self.assertRaises(ValueError):
            vd.prepare("shot", style="typo")


class Direction(Files):
    def test_motion_and_pose(self):
        from tools.video_direction import prepare
        direct = prepare("vase", camera="locked", pose="upright", motion="leaves flutter")
        for text in ["vase", "Fixed tripod", "upright", "leaves flutter"]:
            self.assertIn(text, direct["prompt"])
        for bad in [dict(camera="zoom-ish"), dict(motion=" "), dict(pose=23)]:
            with self.assertRaises(ValueError):
                prepare("scene", **bad)

    def test_native_dual_anchors(self):
        from tools import local_cut, native_mlx, video_catalog
        from fractions import Fraction
        model = next(m for m in video_catalog.load()["models"] if m["adapter"]=="mlx-native")
        take = dict(prompt="leaves flutter", seed=42, first=self.image.name, last="end.png")
        picture(60).save(self.root/take["last"])
        with patch("platform.system",return_value="Darwin"), patch("platform.machine",return_value="arm64"), \
                patch.object(native_mlx,"executable",return_value="mlx"), \
                patch.object(native_mlx.ltx_resources,"snapshot",return_value=dict(
                    ram_mib=16384, available_mib=9000, pressure="normal")), \
                patch.object(local_cut,"verify"), patch.object(subprocess,"run") as run:
            native_mlx.render(self.root,model,take,self.root,self.root,[512,320],49,Fraction(24))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[-8:], ["--image", str(self.image.resolve()), "0", "1.0",
                                    "--image", str((self.root/"end.png").resolve()), "48", "1.0"])
        self.assertEqual(cmd[cmd.index("--seed")+1], "42")


class Continuity(Files):
    def review(self, images, **options):
        from tools.video_continuity import examine
        path = movie(self.root/(str(len(list(self.root.glob("*.mp4"))))+".mp4"), images)
        return examine(path, **options)

    def test_motion_and_subject(self):
        region = [.09, .22, .28, .72]
        good = self.review([picture(10+i) for i in range(25)], region=region,
                           reference=self.image, expected=dict(frames=25, size=[160,96]))
        self.assertTrue(good["passed"], good)
        bad = self.review([picture()]*3 + [picture(colour="lime")]*5, region=region)
        self.assertIn("subject_drift", bad["events"])
        self.assertGreaterEqual(bad["events"]["subject_drift"]["first_frame"], 3)

    def test_flash_colour_and_holds(self):
        bad = self.review([picture()]*13 + [picture(background="white")]*5, end=self.image)
        for reason in ["end_frame_mismatch","palette_drift","luma_jump","frozen_run"]:
            self.assertIn(reason, bad["events"])
        with self.assertRaisesRegex(ValueError, "count"):
            self.review([picture()]*3, expected=dict(size=[160,96], frames=9))

    def test_travel_and_crop(self):
        from tools.video_continuity import fitted_region
        self.assertAlmostEqual(fitted_region(self.image, [.35,.2,.65,.8], (96,96))[0], .25)
        result = self.review([picture(10+2*i) for i in range(22)],
                             region=[.04,.1,.38,.9], travel=.10)
        self.assertIn("subject_travel", result["events"])

    def test_locked_camera(self):
        import numpy as np
        from tools.video_continuity import camera_shift
        first = np.random.default_rng(7).uniform(0,255,(54,96,3))
        self.assertEqual(camera_shift(first, np.roll(first, 4, axis=1)), [4,0])
        self.assertIsNone(camera_shift(first, first))


class Sequence(Files):
    def setUp(self):
        super().setUp()
        from tools import video_batch
        from unittest.mock import Mock
        self.batch = video_batch
        self.plan = self.root / "plan.json"
        self.out = self.root / "out"
        self.renderer = Mock()
        self.renderer.pin.return_value = dict(size=[160,96], model="fixture", sha256="a", bits=4)
        self.good = movie(self.root / "good.mp4", [picture(10+i) for i in range(9)])
        self.bad = movie(self.root / "bad.mp4", [picture(110)]*9)
        self.plan_data = dict(version=1, defaults=dict(image="subject.png", frames=9, camera="locked"),
            shots=[dict(id="one", prompt="first"), dict(id="two", prompt="second")])

    def execute(self, **kwargs):
        self.plan.write_text(json.dumps(self.plan_data))
        return self.batch.run(self.plan, self.out, self.renderer, self.root, **kwargs)

    def report(self):
        return self.batch.read(self.out/"sequence.json")["shots"]

    def outputs(self, *clips):
        iterator = iter(clips)
        def draw(folder, role, prompt, **kwargs):
            folder.mkdir(parents=True)
            target = folder / "generated.mp4"
            clip = next(iterator)
            if isinstance(clip, Exception):
                raise clip
            shutil.copyfile(clip, target)
            return target
        self.renderer.draw.side_effect = draw

    def setup_group(self):
        self.plan_data["defaults"].update(
            checks=dict(regions=dict(costume=dict(box=[.05,.10,.37,.90]))),
            continuity=dict(group="lead", regions=["costume"], max_error=28))
        picture(colour="lime").save(self.root/"green.png")
        self.green = movie(self.root/"green.mp4", [picture(10+i, "lime") for i in range(9)])

    def test_cross_shot_change_and_cache(self):
        self.setup_group()
        self.outputs(self.good, self.good)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.report()["two"]["continuity"]["anchor"], "one")
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 2)
        # Both takes match their own reference, but the anchor changes costume.
        self.plan_data["shots"][0]["image"] = "green.png"
        self.outputs(self.green, self.good, self.good)
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.report()["one"]["status"], "accepted")
        for attempt in self.report()["two"]["attempts"]:
            self.assertEqual(attempt["events"], ["continuity_drift:costume"])

    def test_missing_anchor_blocks_only_its_group(self):
        self.setup_group()
        self.outputs(self.bad, self.bad)
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.report()["two"]["status"], "blocked")
        self.assertEqual(self.renderer.draw.call_count, 2)

    def test_group_validation_before_render(self):
        self.setup_group()
        self.plan_data["shots"][1]["continuity"] = dict(group="lead", regions=["unknown"])
        with self.assertRaises(ValueError):
            self.execute()
        self.renderer.pin.assert_not_called()

    def test_manual_candidate_is_never_selected(self):
        self.plan_data["shots"] = [dict(id="one", prompt="test")]
        self.outputs(self.good, self.good)
        with patch("tools.video_continuity.examine", side_effect=[
                dict(passed=False, events={"pose": {}, "wrist": {}}),
                dict(passed=False, events={"pose": {}})]):
            self.assertEqual(self.execute(), 2)
        result = self.report()["one"]
        self.assertNotIn("video", result)
        self.assertEqual(result["best_rejected"]["seed"], 1)
        self.assertTrue((self.out / result["best_rejected"]["video"]).is_file())
        self.assertFalse(list(self.out.rglob("selected.json")))

    def test_history_reuses_controls_without_reusing_media(self):
        self.renderer.pin.return_value.update(backend="ltx")
        self.outputs(self.good, self.good, self.good)
        with patch("tools.video_continuity.examine", side_effect=[
                dict(passed=False, events={"camera_drift": {}}), dict(passed=True, events={}),
                dict(passed=True, events={})]):
            self.assertEqual(self.execute(), 0)
        calls = self.renderer.draw.call_args_list
        self.assertIsNone(calls[0].kwargs["end"])
        self.assertEqual(calls[2].kwargs["end"], self.image.resolve())
        self.assertIn("camera stays fixed", calls[2].args[2])
        self.assertIn("second", calls[2].args[2])
        self.assertNotIn("first ", calls[2].args[2])
        self.assertNotEqual(self.report()["one"]["video"], self.report()["two"]["video"])

    def test_no_history_and_one_render_budget(self):
        self.outputs(self.bad, self.good)
        self.assertEqual(self.execute(history=False, max_renders=1), 2)
        self.assertEqual(self.renderer.draw.call_count, 2)
        self.assertFalse((self.out/".feedback").exists())

    def test_persistent_budget_survives_reject_and_pin_change(self):
        self.renderer.persist_limit = True
        self.outputs(self.bad, self.bad)
        self.assertEqual(self.execute(history=False, max_renders=1), 2)
        self.assertEqual(self.renderer.draw.call_count, 2)
        self.renderer.pin.return_value["sha256"] = "changed"
        self.assertEqual(self.execute(history=False, max_renders=1), 2)
        self.assertEqual(self.renderer.draw.call_count, 2)
        self.assertEqual(self.report()["one"]["reason"], "render_limit")

    def test_different_camera_isolated(self):
        self.plan_data["shots"][1]["camera"] = "track"
        self.outputs(self.good, self.good, self.good)
        with patch("tools.video_continuity.examine", side_effect=[
                dict(passed=False, events={"camera_drift": {}}), dict(passed=True, events={}),
                dict(passed=True, events={})]):
            self.assertEqual(self.execute(), 0)
        self.assertNotIn("camera stays fixed", self.renderer.draw.call_args.args[2])

    def test_best_passing_take_and_budget(self):
        self.plan_data["shots"] = [dict(id="one", prompt="test", takes=2)]
        self.outputs(self.good, self.bad, self.good)
        with patch("tools.video_continuity.examine", side_effect=[
                dict(passed=True, events={}, max_colour_error=24),
                dict(passed=False, events={"drift": {}}),
                dict(passed=True, events={}, max_colour_error=3)]):
            self.assertEqual(self.execute(), 0)
        result = self.report()["one"]
        self.assertEqual(result["seed"], 2)
        self.assertIsNone(result["attempts"][1]["score"])
        self.assertEqual(result["passing_takes"], 2)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 3)

    def test_uncertain_vision_does_not_spend_retry(self):
        self.plan_data["shots"] = [dict(id="one", prompt="test", takes=2)]
        self.outputs(self.good)
        with patch("tools.shot_review.automatic_models", return_value=["fixture"]), \
                patch("tools.shot_review.review_samples", return_value=dict(verdict="uncertain")):
            self.assertEqual(self.execute(vision="required"), 2)
        self.assertEqual(self.renderer.draw.call_count, 1)

    def test_selective_retry_resume_and_edits(self):
        self.outputs(self.good, self.bad, self.good)
        self.assertEqual(self.execute(), 0)
        before = self.report()
        self.assertEqual([r["seed"] for r in before["two"]["attempts"]], [0,1])
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 3)
        self.assertEqual(self.report()["one"]["status"], "reused")
        self.plan_data["shots"][1]["motion"] = "moves gently"
        self.outputs(self.good)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 4)
        self.assertEqual(self.report()["one"]["video"], before["one"]["video"])
        self.assertNotEqual(self.report()["two"]["video"], before["two"]["video"])
        self.outputs(self.bad, self.bad)
        self.assertEqual(self.execute(redo=["one"]), 2)
        self.assertEqual(self.report()["one"]["status"], "retained")
        self.assertEqual(self.report()["one"]["video"], before["one"]["video"])
        self.assertEqual(self.report()["two"]["status"], "reused")

    def test_no_motion_failure_and_corrupted_cache(self):
        from tools.local_cut import NoVisibleMotion
        self.outputs(NoVisibleMotion("frozen"), self.bad, self.good)
        self.assertEqual(self.execute(), 2)
        report = self.report()
        self.assertNotIn("video", report["one"])
        self.assertEqual(report["two"]["status"], "accepted")
        (self.out / report["two"]["video"]).write_bytes(b"changed")
        self.outputs(self.good, self.good)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.report()["one"]["seed"], 2)
        self.assertEqual(self.report()["two"]["status"], "accepted")

    def test_memory_is_not_a_quality_retry(self):
        from tools.ltx_resources import MemoryDeferred
        self.outputs(MemoryDeferred("later"))
        with self.assertRaises(MemoryDeferred):
            self.execute()
        self.assertEqual(self.renderer.draw.call_count, 1)
        self.assertEqual(self.batch.read(self.out/"sequence.json")["status"], "interrupted")

    def test_validate_all_before_inference(self):
        for mistake in [dict(image="../other.png"),dict(style="typo"),dict(seed=-1),
                        dict(id="one"),dict(frames=24),dict(end="missing"),dict(travel=.1)]:
            self.plan_data["shots"][1] = dict(dict(id="two", prompt="second"), **mistake)
            with self.assertRaises(ValueError):
                self.execute()
        self.renderer.pin.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_character_and_shared_keyframe(self):
        from tools.video_characters import register
        register(self.root, "square", self.image, "red square")
        self.plan_data["defaults"] = dict(frames=9, style="anime")
        self.plan_data["shots"] = [dict(id="one", character="square", prompt="motion"),
            dict(id="two", keyframe="make a draft", prompt="left"),
            dict(id="three", keyframe="make a draft", prompt="right")]
        self.outputs(self.good, self.good, self.good, self.good)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 4)
        self.assertIn("red square",self.renderer.draw.call_args_list[0].args[2])
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.renderer.draw.call_count, 4)

    def test_cli_through_real_job_and_receipt(self):
        from tools import video_sequence, local_video_ai
        import ltx_ready
        import os
        self.plan_data["shots"] = [dict(id="one",prompt="deliberate motion")]
        self.plan.write_text(json.dumps(self.plan_data))
        def generate(folder, take, work, size, count, fps):
            self.assertTrue((folder / take["first"]).is_file())
            self.assertEqual((size, count, take["role"]), ([160,96],9,"image-to-video"))
            result = work / "generated.mp4"
            shutil.copyfile(self.good, result)
            return result, dict(seconds=1)
        with patch.dict(os.environ), patch.object(ltx_ready,"ROOT",self.root), \
                patch.object(video_sequence.Renderer,"pin",return_value=self.renderer.pin.return_value), \
                patch.object(ltx_ready,"execution_probe",return_value=dict(blockers=[])), \
                patch.object(local_video_ai,"generate",side_effect=generate):
            self.assertEqual(video_sequence.main(ltx_ready,["sequence",str(self.plan),"--out",str(self.out)]),0)
        self.assertTrue((self.out/self.report()["one"]["video"]).with_name("generation.json").is_file())

    def test_sequence_video_fallback_and_changed_pin(self):
        self.plan_data["defaults"].pop("image")
        self.plan_data["shots"] = [dict(id="one", prompt="test")]
        self.outputs(self.good, self.good)
        fallback = ("video",self.good,0)
        self.assertEqual(self.execute(fallback=fallback),0)
        self.renderer.pin.return_value.update(seconds=123)
        self.assertEqual(self.execute(fallback=fallback),0)
        self.assertEqual(self.renderer.draw.call_count,1)
        self.renderer.pin.return_value.update(sha256="changed")
        self.assertEqual(self.execute(fallback=fallback),0)
        self.assertEqual(self.renderer.draw.call_count,2)

    def test_subject_constraint_rejects_motion_and_stops_at_limit(self):
        self.plan_data["shots"] = [dict(id="one",prompt="fixed subject")]
        self.outputs(self.good,self.good)
        self.assertEqual(self.execute(region=[.04,.1,.38,.9],travel=.01),2)
        self.assertEqual(self.renderer.draw.call_count,2)
        self.assertIn("subject_travel", self.report()["one"]["attempts"][-1]["events"])

    def test_dry_run_does_not_render_or_write(self):
        import io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.execute(dry_run=True),0)
        self.assertEqual(len(json.loads(output.getvalue())),2)
        self.assertFalse(self.out.exists())
        self.renderer.pin.assert_not_called()


class FrameSync(unittest.TestCase):
    def test_passthrough_by_binary(self):
        from tools.studio_runtime import frame_passthrough
        from types import SimpleNamespace
        for name, help_text, expected in [
                ("modern", b"-fps_mode[:stream] ", ("-fps_mode", "passthrough")),
                ("both", b"-vsync <>\n-fps_mode ", ("-fps_mode", "passthrough")),
                ("old", b"-vsync <> ", ("-vsync", "0")),
                ("limited", b"", ("-fps_mode", "passthrough"))]:
            with self.subTest(name=name), patch.object(subprocess, "run",
                    return_value=SimpleNamespace(returncode=0, stdout=help_text)) as probe:
                self.assertEqual(frame_passthrough(name), expected)
                self.assertEqual(frame_passthrough(name), expected)
                probe.assert_called_once()


class ResumeReview(Files):
    def setUp(self):
        super().setUp()
        import os
        import ltx_ready
        from tools import local_video_ai, video_sequence, video_continuity
        self.video = movie(self.root/"original.mp4", [picture(10+i) for i in range(9)])
        self.out = self.root/"output"
        self.plan = self.root/"sequence.json"
        self.plan.write_text(json.dumps(dict(version=1, shots=[dict(id="one", image=self.image.name,
            frames=9, prompt="moving", seed=42)])))
        self.run_cli = lambda *args: video_sequence.main(ltx_ready, [
            "sequence", str(self.plan), "--out", str(self.out), *args])
        self.pin = dict(size=[160,96], model="fixture", sha256="verified", bits=4)
        def generate(folder, take, work, size, count, fps):
            result = work / "generated.mp4"
            shutil.copyfile(self.video, result)
            return result, dict(seconds=1, model=dict(name="fixture", sha256="verified"))
        self.enterContext(patch.dict(os.environ))
        self.enterContext(patch.object(ltx_ready, "ROOT", self.root))
        self.enterContext(patch.object(video_sequence.Renderer, "pin", return_value=self.pin))
        self.enterContext(patch.object(ltx_ready, "execution_probe", return_value=dict(blockers=[])))
        self.inference = self.enterContext(patch.object(local_video_ai, "generate", side_effect=generate))
        with patch.object(video_continuity, "examine", side_effect=ValueError("FFmpeg failed")):
            self.assertEqual(self.run_cli(), 1)
        self.original = next(self.out.glob("one/*/attempt-*/work/render/generated.mp4"))
        self.assertEqual(self.inference.call_count, 1)

    def test_guidance_receipt_and_tamper(self):
        self.pin["backend"] = "mlx-native"
        self.video = movie(self.root/"guide.mp4", [picture(10+i*3) for i in range(25)])
        item = dict(id="guide", image=self.image.name, frames=25, prompt="moving",
                    guidance=dict(video="guide.mp4", strength=.45))
        self.plan.write_text(json.dumps(dict(version=1, shots=[item])))
        with patch("tools.video_continuity.examine", return_value=dict(passed=True, events={})):
            self.assertEqual(self.run_cli(), 0)
            work, take = self.inference.call_args.args[:2]
            self.assertEqual([k["frame"] for k in take["keyframes"]], [8, 16])
            guide = work / "guide-000016.png"
            self.assertEqual(ref.still(guide).tobytes(), ref.frame(self.video, 16/24).tobytes())
            self.assertEqual(self.run_cli("--review-only"), 0)
            guide.write_bytes(b"modified")
            self.assertEqual(self.run_cli("--review-only"), 1)
            self.assertEqual(self.inference.call_count, 2)

    def test_guidance_hold_and_unsupported_pin(self):
        self.video = movie(self.root/"hold.mp4", [picture(10+i//3) for i in range(49)])
        item = dict(id="hold", image=self.image.name, frames=49, prompt="moving", anchors="hold",
                    camera="locked", guidance=dict(every=16, strength=.4))
        self.plan.write_text(json.dumps(dict(version=1, shots=[item])))
        self.pin["backend"] = "wan"
        self.assertEqual(self.run_cli(), 1)
        self.assertEqual(self.inference.call_count, 1)
        self.pin["backend"] = "ltx"
        with patch("tools.video_continuity.examine", return_value=dict(passed=True, events={})):
            self.assertEqual(self.run_cli(), 0)
            take = self.inference.call_args.args[1]
            self.assertEqual(take["keyframes"], [dict(frame=i, image="reference.png", strength=.4)
                                                 for i in (16, 32)])
            self.assertEqual(self.run_cli("--review-only"), 0)
            self.assertEqual(self.inference.call_count, 2)

    def test_anchored_retry_receipt_and_replay(self):
        self.pin["backend"] = "mlx-native"
        self.video = movie(self.root/"retry.mp4", [picture(10+i//3) for i in range(17)])
        self.plan.write_text(json.dumps(dict(version=1, shots=[dict(id="one", image=self.image.name,
            frames=17, camera="locked", prompt="moving", seed=42, checks=dict(
                regions=dict(hand=dict(box=[.05,.1,.38,.9]), arm=dict(box=[.5,.2,.8,.8])),
                pose=[dict(part="hand", anchor="arm", limit=.1)]))])))
        with patch("tools.video_continuity.examine", side_effect=[
                dict(passed=False, events={"pose_change:hand:arm": {}}), dict(passed=True, events={})]):
            self.assertEqual(self.run_cli(), 0)
        take = self.inference.call_args.args[1]
        self.assertEqual((take["hold_frame"], take["last"]), (8, "end.png"))
        self.assertIn("relative to the arm", take["prompt"])
        with patch("tools.video_continuity.examine", return_value=dict(passed=True, events={})) as review:
            self.assertEqual(self.run_cli("--review-only"), 0)
            self.assertEqual(review.call_count, 2)
        self.assertEqual(self.inference.call_count, 3)

    def test_policy_change_rechecks_selected_without_inference(self):
        self.assertEqual(self.run_cli(), 0)
        policy = self.root / "policy.json"
        policy.write_text(json.dumps(dict(regions=dict(
            subject=dict(box=[.04,.1,.38,.9], travel=.01)))))
        self.assertEqual(self.run_cli("--review-only", "--checks", str(policy)), 2)
        self.assertTrue(self.original.is_file())
        self.assertEqual(self.run_cli("--review-only"), 0)
        self.assertEqual(self.inference.call_count, 1)

    def test_automatic_resume(self):
        self.assertEqual(self.run_cli(), 0)
        result = json.loads((self.out/"sequence.json").read_text())["shots"]["one"]
        self.assertEqual(self.out/result["video"], self.original)
        self.assertEqual(result["seed"], 42)
        self.assertEqual(self.inference.call_count, 1)

    def test_review_only_never_retries(self):
        from tools import video_continuity
        with patch.object(video_continuity, "examine", return_value=dict(passed=False, events={"drift":{}})):
            self.assertEqual(self.run_cli("--review-only"), 2)
        self.assertEqual(self.inference.call_count, 1)
        self.assertEqual(self.run_cli("--review-only"), 0)
        self.assertEqual(self.inference.call_count, 1)

    def test_changed_video_or_reference_is_rejected(self):
        data = self.original.read_bytes()
        self.original.write_bytes(data + b"changed")
        self.assertEqual(self.run_cli("--review-only"), 1)
        self.original.write_bytes(data)
        (self.original.parents[1]/"reference.png").write_bytes(b"changed")
        self.assertEqual(self.run_cli("--review-only"), 1)
        self.assertEqual(self.inference.call_count, 1)

    def test_failed_review_retries_with_next_seed(self):
        from tools import video_continuity
        with patch.object(video_continuity, "examine", side_effect=[
                dict(passed=False, events={"drift":{}}),dict(passed=True, events={})]):
            self.assertEqual(self.run_cli(), 0)
        self.assertEqual(self.inference.call_count, 2)
        self.assertEqual(self.inference.call_args.args[1]["seed"], 43)
