import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from tools import enhance, fidelity_detail, fidelity_models as models, fidelity_review
from tools import hybrid, local_cut, production, video_batch


class Fidelity(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        change = patch.dict(os.environ,STUDIO_ENHANCE_ROOT=str(self.root/"cache"))
        change.start()
        self.addCleanup(change.stop)

    def test_offline_and_corrupt(self):
        with patch.object(models,"urlopen") as network:
            self.assertIsNone(models.weights("anime"))
            self.assertFalse(network.called)
            target = models.destination("anime")
            target.parent.mkdir()
            target.write_bytes(b"x"*models.LOCK["anime"]["bytes"])
            with self.assertRaisesRegex(ValueError,"Checksum"):
                models.weights("anime",True)
            self.assertFalse(network.called)
        self.assertEqual(models.family("documentary"),"general")
        self.assertEqual(models.family("illustration"),"anime")

    def test_bad_download(self):
        with patch.object(models,"urlopen") as network:
            response = network.return_value.__enter__.return_value
            response.geturl.return_value = "https://example.org"
            response.read.return_value = b"broken"
            with self.assertRaisesRegex(ValueError,"Incorrect model"):
                models.weights("general",True)
            self.assertFalse(models.destination("general").exists())

    def test_calibration(self):
        row = dict(budget_mib=12000,required_mib=7168)
        pin = dict(size=[512,320],system=dict(memory_gib=16),sha256="test",model="local",
                   backend="mlx-native",bits=4)
        tried = []
        def benchmark(report,trial):
            tried.append(report["preview_size"])
            if len(tried)==1:
                raise ValueError("no motion")
            report.update(render_subdir=".",exit_code=0,seconds=17,benchmark_frames=25,
                          visual=dict(rejection=None),conditioning=dict(verified=True))
            video_batch.write(trial/"generation.json",dict(model=pin,job=dict(size=report["preview_size"])))
        ready = SimpleNamespace(ROOT=self.root,execution_probe=lambda *a:row,require_ready=lambda r:None,
                                benchmark=benchmark)
        renderer = SimpleNamespace(ready=ready,folder=self.root,production_frames=49,calibrate=True,
                                   deadline=lambda:None)
        for _ in range(2):
            self.assertEqual(production.measured_size(renderer,pin,row),[640,384])
        self.assertEqual(tried,[[768,448],[640,384]])
        renderer.calibrate = False
        self.assertEqual(production.measured_size(renderer,pin,dict(row,budget_mib=8000)),pin["size"])

    def test_no_ghost_and_revert(self):
        a = Image.new("RGB",(64,64),"#333333")
        b = Image.new("RGB",a.size,"#eeeeee")
        stable = fidelity_detail.Stabilize()
        stable.apply(a,a,b)
        self.assertEqual(stable.apply(b,b,b).tobytes(),b.tobytes())
        entry = {}
        self.assertIs(fidelity_review.protect(a,b,entry),a)
        self.assertEqual(entry["reverted"],1)
        a.save(self.root/"ref.png")
        reference = fidelity_detail.Reference(self.root/"ref.png",a.size,a.size,entry)
        self.assertIs(reference.apply(b,b),b)
        self.assertFalse(entry["reference"]["matched"])

    def fixture(self):
        path = self.root/"source.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","testsrc2=s=160x96:r=24",
                      "-f","lavfi","-i","sine=frequency=500:sample_rate=48000",
                      "-t","0.5","-c:a","aac","-c:v","libx264",path)
        return path

    def test_enhance(self):
        source = self.fixture()
        out = self.root/"result"
        args = [str(source),"--out",str(out),"--style","anime","--compare","--faces","off"]
        self.assertEqual(enhance.main(args),1)
        self.assertFalse(out.exists())
        self.assertEqual(enhance.main(args+["--upscaler","lanczos"]),0)
        local_cut.verify(out/"master.mp4",24,12,sound=True)
        local_cut.verify(out/"compare.mp4",24,12,sound=True)
        report = video_batch.read(out/"cinema.json")
        self.assertEqual(report["audio_mode"],"copy")
        self.assertEqual(report["source_size"],[160,96])
        self.assertIn("edges",report["fidelity"]["shots"][0])
        self.assertEqual(enhance.main(args+["--upscaler","lanczos"]),1)

    def test_degraded(self):
        source = self.fixture()
        out = self.root/"result"
        with patch.dict(os.environ,STUDIO_REALESRGAN="missing-mock-realesrgan"):
            status = hybrid.main(["--prompt","A street.","--quality","production",
                                  "--out",str(out),"--clip",f"1={source}","--vision","off","--faces","off"])
        self.assertEqual(status,2)
        report = video_batch.read(out/"hybrid.json")
        self.assertTrue(report["fidelity"]["degraded"])
        self.assertIn("enhancement_unavailable",report["events"])
        self.assertEqual(video_batch.read(out/"edit"/"timeline.json")["video_crf"],0)
        self.assertEqual(enhance.main([str(out),"--out",str(self.root/"again"),"--upscaler","lanczos","--faces","off"]),0)


@unittest.skipUnless(os.getenv("STUDIO_TEST_RESTORATION")=="1","Needs both verified style checkpoints and PyTorch")
class Installed(unittest.TestCase):
    def test_tile_boundaries(self):
        from PIL import ImageChops
        source = Image.effect_noise((113,87),48).convert("RGB")
        for style in ("anime","general"):
            engine = models.Restorer(style,models.weights(style),"cpu")
            full = engine(source)
            engine.tile = 64
            tiled = engine(source)
            self.assertEqual(tiled.size,(452,348))
            self.assertLessEqual(max(hi for _,hi in ImageChops.difference(full,tiled).getextrema()),1)

    def test_real_hybrid(self):
        with TemporaryDirectory() as folder:
            source,out = Path(folder)/"input.mp4",Path(folder)/"output"
            local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","testsrc2=s=160x96:r=24",
                          "-frames:v","12",source)
            status = hybrid.main(["--prompt","The harbour in the wind.","--quality","production",
                                  "--upscaler","neural","--enhance-device","cpu","--out",str(out),
                                  "--clip",f"1={source}","--vision","off","--compare"])
            report = video_batch.read(out/"hybrid.json")
            self.assertIn(status,(0,2))
            self.assertEqual(report["scaling"],"realesr-general-x4v3")
            self.assertFalse(report["fidelity"]["degraded"])
            local_cut.verify(out/"finish"/"master.mp4",24,12,sound=True)
            local_cut.verify(out/"finish"/"compare.mp4",24,12,sound=True)
