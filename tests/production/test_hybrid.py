"""Offline planning and small media proofs. No installed neural models required."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from PIL import Image

from tools import hybrid, hybrid_routes as routes, hybrid_art, local_cut, video_batch, video_guidance
from tools.studio_runtime import find_tool


class Hybrid(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(shots=[dict(id="shot-001",frames=25,keyframe="Rain")])
        self.scene = self.root/"scene.blend"
        self.scene.write_bytes(b"sample")
        self.inventory = dict(hardware=dict(available_mb=7000,gpu=[],disk_mb=12000),routes={"blender":dict(reason=None,runtime="blender")})
        self.eligible = {"image-to-video":[dict(present=True,adapter="mlx-native",setup=None)]}

    def test_guide_and_native_selection(self):
        def choice(style,ranked):
            return routes.decide(self.plan,{1:self.scene},{},style,self.inventory,ranked,None)[0]
        self.assertEqual(choice("commercial",self.eligible)["motion"],"blender")
        self.assertEqual(choice("anime",self.eligible)["guide"],"blender")
        self.assertEqual(choice("anime",{"image-to-video":[]})["motion"],"blender")
        self.inventory["routes"]["blender"]["reason"]="Missing Blender"
        with self.assertRaisesRegex(ValueError,"Missing Blender"):
            choice("anime",self.eligible)

    def test_bloodshot_trust_and_identity(self):
        path = self.root/"rain.blood"
        path.write_bytes(b"scene")
        inventory = dict(hardware=self.inventory["hardware"],tools=dict(bloodshot_launcher=None),
                         routes=dict(bloodshot=dict(runtime="/local/other",reason=None)))
        with self.assertRaisesRegex(ValueError,"does not match"):
            routes.native(path,inventory)
        inventory["routes"]["bloodshot"]["runtime"]="/local/rain"
        self.assertEqual(routes.native(path,inventory)["film"],"rain")
        inventory["routes"]["bloodshot"]["reason"]="Review the local source"
        with self.assertRaisesRegex(ValueError,"Review"):
            routes.native(path,inventory)

    def test_preserve_references_and_handoffs(self):
        plan = dict(shots=[dict(id="first",frames=17,image="art.png"),
                           dict(id="second",frames=25,continue_from="first"),
                           dict(id="third",frames=33,keyframe="Sunset")])
        rows = routes.decide(plan,{},{},"anime",{},self.eligible,"weights")
        self.assertEqual([r["art"] for r in rows],["reference","handoff","diffusion"])
        self.assertEqual(routes.decide(plan,{},{},"anime",{},self.eligible,None)[2]["art"],"cinematic")

    def test_source_validation(self):
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            routes.numbered([f"1={self.scene}"]*2,1)
        self.plan["shots"][0]["frames"] = 9
        with self.assertRaisesRegex(ValueError,"17 frames"):
            routes.decide(self.plan,{},{1:self.scene},"anime",self.inventory,self.eligible,None)
        self.plan["shots"][0] = dict(id="x",frames=17,clip="file.mp4")
        with self.assertRaisesRegex(ValueError,"conflicts"):
            routes.decide(self.plan,{1:self.scene},{},"anime",self.inventory,self.eligible,None)

    def test_devices_and_art_memory(self):
        gpu = dict(total_mb=4096,free_mb=20)
        hw = dict(os="Windows",arch="AMD64",gpu=[gpu],ram_mb=16384,available_mb=500)
        self.assertEqual(routes.capacity(hw)["vram_mib"],4096)
        self.assertEqual(routes.capacity(hw)["ram_mib"],16384)
        self.assertEqual(routes.capacity(dict(hw,os="Darwin",arch="arm64",gpu=[]))["device"],"mps")
        self.assertEqual(hybrid_art.device_plan("StableDiffusionPipeline","cuda",4096)["offload"],"sequential")
        self.assertIsNone(hybrid_art.device_plan("StableDiffusionXLPipeline","mps",0)["offload"])

    def test_art_rejects_blanks_and_custom_scripts(self):
        solid = Image.new("RGB",(512,320))
        with self.assertRaisesRegex(ValueError,"No usable"):
            hybrid_art.choose([solid],self.root,5)
        selected = hybrid_art.choose([solid,Image.linear_gradient("L")],self.root,5)
        self.assertEqual(selected["seed"],6)
        video_batch.write(self.root/"model_index.json",dict(_class_name="StableDiffusionPipeline"))
        self.assertEqual(hybrid_art.describe(self.root),"StableDiffusionPipeline")
        (self.root/"custom.py").touch()
        with self.assertRaisesRegex(ValueError,"Custom"):
            hybrid_art.describe(self.root)

    def test_plan_only(self):
        path = self.root/"plan"
        art = self.root/"image.png"
        Image.linear_gradient("L").save(art)
        args = ["--prompt","A traveller walks at night. Then she turns.","--studio","anime",
                "--image",str(art),"--plan-only","--out",str(path)]
        with mock.patch.object(hybrid.story_direct,"render") as render:
            self.assertEqual(hybrid.main(args),0)
            render.assert_not_called()
        report = video_batch.read(path/"hybrid.json")
        self.assertEqual([r["art"] for r in report["shots"]],["reference","handoff"])
        self.assertEqual(report["look"],"moon")
        self.assertEqual(hybrid.main(args),1)
        self.assertEqual(video_batch.read(path/"hybrid.json"),report)

    def test_vision_is_explicit(self):
        with mock.patch("tools.shot_review.automatic_models",return_value=[]):
            self.assertIsNone(hybrid.vision_mode("auto"))
            with self.assertRaisesRegex(ValueError,"Required vision"):
                hybrid.vision_mode("required")
        with mock.patch("tools.shot_review.automatic_models",return_value=["vision"]), mock.patch.dict(
                "os.environ",{"STUDIO_VISION_MODEL":"auto"}):
            self.assertEqual(hybrid.vision_mode("auto"),"required")

    def movie(self,moving=True):
        if not all(find_tool(n,False) for n in ("ffmpeg","ffprobe")):
            self.skipTest("FFmpeg tools missing")
        src = self.root/"in.mp4"
        generator = "testsrc2=" if moving else "color=black:"
        local_cut.run("ffmpeg","-f","lavfi","-i",generator+"s=160x96:r=24",
                      "-frames:v","25","-c:v","libx264",src)
        return src

    def test_real_motion_guide(self):
        movie = self.movie()
        paths = {1:movie}
        rows = routes.decide(self.plan,{},paths,"anime",self.inventory,self.eligible,None)
        args = mock.Mock(guide_strength=.32)
        self.plan.update(version=1)
        self.plan["shots"][0]["prompt"]="Pan along the water"
        hybrid.materialize(self.root,self.plan,rows,paths,self.inventory,args)
        verified = video_batch.parse(self.root/"plan.json",self.root)["shot-001"]
        keys = video_guidance.prepare(verified.source["guidance"],verified.files["performance"],
                                      self.root,25,(160,96))
        self.assertEqual([k["frame"] for k in keys],[8,16])
        self.assertTrue(verified.files["image"].is_file())
        self.assertTrue((self.root/keys[1]["image"]).is_file())

    def test_real_clip_and_overlay(self):
        path = self.root/"result"
        overlay = self.root/"overlay.png"
        Image.new("RGBA",(160,96),(248,100,15,25)).save(overlay)
        result = hybrid.main(["--prompt","A test camera tracks movement.","--clip","1="+str(self.movie()),
                              "--overlay","1="+str(overlay),"--out",str(path),"--vision","off"])
        self.assertEqual(result,0)
        report = json.loads((path/"hybrid.json").read_text())
        self.assertEqual(report["status"],"technical_pass")
        self.assertEqual(report["creative_review"],"pending")
        self.assertEqual(report["shots"][0]["motion"],"clip")
        finished = video_batch.read(path/"finish"/"cinema.json")
        self.assertEqual(finished["origin"]["overlay_sha256"],report["overlays"])
        local_cut.verify(path/report["output"],24,25)

    def test_rejection_stops_export(self):
        path = self.root/"flagged"
        result = hybrid.main(["--prompt","The harbour wakes.","--clip","1="+str(self.movie(False)),
                              "--out",str(path),"--vision","off"])
        self.assertEqual(result,2)
        self.assertEqual(video_batch.read(path/"hybrid.json")["status"],"needs_review")
        self.assertFalse((path/"finish").exists())

    def test_art_on_multiple_cuts(self):
        art = self.root/"art.png"
        Image.linear_gradient("L").save(art)
        path = self.root/"story"
        args = ["--prompt","A harbour. Then a sailboat.","--image",str(art),
                "--art",f"2={art}","--plan-only","--out",str(path)]
        self.assertEqual(hybrid.main(args),1)
        self.assertFalse(path.exists())
        self.assertEqual(hybrid.main(args+["--transition","cuts"]),0)
        shots = video_batch.read(path/"hybrid.json")["shots"]
        self.assertEqual([r["art"] for r in shots],["reference","reference"])
        self.assertEqual(shots[0]["reference_sha256"],shots[1]["reference_sha256"])

    def test_required_vision_rejects_before_assembly(self):
        path = self.root/"uncertain"
        with mock.patch("tools.shot_review.automatic_models",return_value=["local"]), mock.patch.dict(
                "os.environ",{"STUDIO_VISION_MODEL":"auto"}), mock.patch(
                    "tools.shot_review.review_samples",return_value=dict(verdict="revise",model="local",
                     defects=[dict(frame=0,issue="Wrong subject",confidence=.9)])):
            result = hybrid.main(["--prompt","A camera tracks the boat.","--clip",f"1={self.movie()}",
                                  "--out",str(path)])
        self.assertEqual(result,2)
        self.assertFalse((path/"edit").exists())
        self.assertEqual(video_batch.read(path/"hybrid.json")["vision_policy"],"required")

    def test_matched_cuts_never_request_new_art(self):
        plan = dict(shots=[dict(id="third",frames=25)])
        result = routes.decide(plan,{},{},"anime",{},self.eligible,"weights",matched={"third"})
        self.assertEqual(result[0]["art"],"handoff")

    def test_diffusion_plan_needs_no_gpu_or_download(self):
        path = self.root/"diffusion"
        video_batch.write(self.root/"model_index.json",dict(_class_name="StableDiffusionXLPipeline"))
        args = ["--prompt","A stylized train at night.","--image-model",str(self.root),
                "--studio","anime","--plan-only","--out",str(path)]
        self.assertEqual(hybrid.main(args),0)
        shot = video_batch.read(path/"hybrid.json")["shots"][0]
        self.assertEqual(shot["art"],"diffusion")
        self.assertIn("Hand-drawn",shot["art_prompt"])
        self.assertFalse((path/"art").exists())
