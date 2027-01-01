"""Exercise provisioning and CLI transport offline, without neural weights."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from studio_backend.finishing import catalog, director, media, providers, setup
from studio_backend.finishing.options import FinishingOptions
from studio_backend.resources import ExecutionPolicy


M4=dict(os="Darwin",arch="arm64",ram_mb=16384,gpu=[dict(name="Apple M4",unified_memory=True)])
RTX3050=dict(os="Windows",arch="AMD64",ram_mb=16384,gpu=[dict(name="GeForce RTX 3050",total_mb=4096)])
RTX4090=dict(os="Linux",arch="x86_64",ram_mb=32768,gpu=[dict(name="GeForce RTX 4090",total_mb=24564)])


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.env=patch.dict(os.environ,{"RUSHES_FINISH_CACHE":str(self.root/"cache"),
                                        "STUDIO_ENHANCE_ROOT":str(self.root/"enhancement")})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_hardware_and_policy(self):
        with patch.object(catalog,"discover",return_value={}),patch.object(catalog,"find_tool",return_value="available"):
            for host, expected, device in [(M4,"seedvr2-3b","mps"),(RTX3050,"realesrgan","cuda"),(RTX4090,"seedvr2-3b","cuda")]:
                with patch.object(catalog,"machine",return_value=host):
                    row=setup.plan("cinematic")["selected"]
                    self.assertEqual((row["id"],row["device"]),(expected,device))
            with patch.object(catalog,"machine",return_value=M4):
                self.assertEqual(setup.plan("anime","low")["selected"]["id"],"realesrgan")
                self.assertEqual(setup.plan("anime","balanced")["selected"]["id"],"realesrgan")
                self.assertIsNone(setup.plan("anime","low","seedvr2-3b")["selected"])

    def test_approval_is_owner_only_and_dry_run_changes_nothing(self):
        for dry,expected in [(True,"planned"),(False,"approval_required")]:
            args=argparse.Namespace(auto=True,provider=None,task="restore",style="cinematic",
                resource_mode="auto",video=None,out=None,dry_run=dry,reviewed_licenses=False)
            with patch.object(setup,"plan",return_value={"selected":{"id":"seedvr2-3b"}}),patch.object(setup,"install") as install:
                self.assertEqual(setup.execute(args)["status"],expected)
                install.assert_not_called()
            self.assertFalse(catalog.home().exists())

    def test_verify_existing_and_corrupt_download(self):
        path=self.root/"weights"
        data=b"test weights"
        spec=dict(name="weights",bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),url="https://example.invalid/weights")
        class Response(io.BytesIO):
            def geturl(self):
                return spec["url"]
        with patch.object(setup,"urlopen",return_value=Response(b"x"*len(data))):
            with self.assertRaisesRegex(ValueError,"checksum"):
                setup.asset(path,spec)
        self.assertFalse(path.exists())
        self.assertEqual(list(self.root.iterdir()),[])
        with patch.object(setup,"urlopen",return_value=Response(data)):
            setup.asset(path,spec)
        with patch.object(setup,"urlopen") as request:
            setup.asset(path,spec)
            request.assert_not_called()
        path.write_bytes(b"x"*len(data))
        with self.assertRaisesRegex(ValueError,"failed verification"):
            setup.asset(path,spec)

    def test_install_publishes_only_complete_manifest(self):
        recipe=next(r for r in setup.recipes() if r["id"]=="seedvr2-3b")
        selected=dict(device="mps",download_bytes=0)
        root=catalog.home()
        py=self.root/"python"
        py.write_text("fixture")
        receipt=self.root/"receipt"
        receipt.write_text("fixture")
        def source(_,folder):
            folder.mkdir(parents=True)
            (folder/recipe["runtime"]["script"]).write_text("fixture")
        with patch.object(setup,"git_source",side_effect=source),patch.object(setup,"setup_runtime",return_value=(py,receipt)),patch.object(
            setup.shutil,"disk_usage",return_value=type("Disk",(),{"free":100*setup.GIB})()),patch.object(setup,"asset",side_effect=ValueError("incomplete")):
            with self.assertRaisesRegex(ValueError,"incomplete"):
                setup.install(recipe,selected,"cinematic")
        self.assertFalse((root/"workflows/seedvr2-3b.json").exists())
        self.assertFalse((root/".setup-lock").exists())

    def test_native_registration_is_explicit_and_persistent(self):
        exe=self.root/("rife.exe" if os.name=="nt" else "rife")
        exe.write_text("fixture")
        exe.chmod(0o755)
        models=self.root/"rife-v4.6"
        models.mkdir()
        (models/"flownet.bin").write_bytes(b"fixture")
        (models/"flownet.param").write_bytes(b"fixture")
        args=argparse.Namespace(provider="rife",task="interpolate",runtime_path=exe,model_path=models,
                               style="general",reviewed_licenses=True,dry_run=True)
        self.assertEqual(setup.register_native(args)["status"],"planned")
        self.assertFalse(catalog.home().exists())
        args.dry_run=False
        self.assertIsNone(setup.register_native(args))
        rows=catalog.discover()
        self.assertTrue(rows["rife"]["configured"])
        self.assertEqual(rows["rife"]["binary"],str(exe))

    def test_failed_cli_preserves_complete_log_and_exact_window(self):
        root=catalog.home()/"workflows"
        root.mkdir(parents=True)
        weight=self.root/"fixture.weights"
        weight.write_bytes(b"fixture")
        script=self.root/"failure.py"
        script.write_text(
            'import pathlib,sys,subprocess\n'
            'src,out,w,h=sys.argv[1:]\n'
            'marker=pathlib.Path("first-window")\n'
            'if marker.exists():\n'
            '    print("LOG_START",flush=True)\n'
            '    print("x"*9000,flush=True)\n'
            '    raise RuntimeError("FINAL_INFERENCE_EXCEPTION")\n'
            'marker.touch()\n'
            'subprocess.run(["ffmpeg","-v","error","-i",src,"-vf",f"scale={w}:{h}",'
            '"-an","-c:v","libx264","-threads","1",out],check=True)\n')
        spec=dict(task="restore",runtime="cli",model="fixture",revision="v1",
            weights=[str(weight)],python=sys.executable,script=str(script),
            cwd=str(self.root),device="cpu",min_ram_mib=1024,
            argv=["{input}","{output}","{width}","{height}"])
        (root/"fixture.json").write_text(json.dumps(spec))
        source=self.root/"video.mp4"
        media.ff("-f","lavfi","-i","testsrc2=s=160x96:r=24:d=1","-c:v","libx264","-threads","1",source)
        out=self.root/"failure"
        options=FinishingOptions(resolution="source",style="general",faces="off",
            window_frames=8,overlap=2,detect_cuts=False,
            upscaler=ExecutionPolicy(mode="strict",provider="fixture"),
            interpolator=ExecutionPolicy(mode="strict",provider="preserve"))
        with patch.object(providers,"admission"):
            report=director.finish(source,out,options)
        self.assertEqual(report["status"],"failed",report)
        attempt=report["attempts"][0]
        self.assertEqual(attempt["stage"],"restore")
        self.assertIn("FINAL_INFERENCE_EXCEPTION",attempt["reason"])
        self.assertIn("exit 1",attempt["reason"])
        self.assertEqual(attempt["window"],dict(core_start=8,core_end=16,context_start=6,context_end=18))
        self.assertEqual(len(attempt["logs"]),1)
        log=out/attempt["logs"][0]
        self.assertIn("LOG_START",log.read_text())
        self.assertIn("x"*9000,log.read_text())
        self.assertIn("FINAL_INFERENCE_EXCEPTION",log.read_text())
        self.assertFalse(list(out.glob("attempt-*")))
        self.assertFalse((out/"master.mp4").exists())
        self.assertEqual(json.loads((out/"finish.json").read_text())["attempts"],report["attempts"])

    def test_cli_timeout_preserves_last_error(self):
        from fractions import Fraction
        def fail(*args,**kwargs):
            kwargs["stdout"].write(b"diagnostic before timeout\n")
            raise subprocess.TimeoutExpired(args[0],3600)
        spec=dict(python=sys.executable,script=str(self.root/"fixture.py"),cwd=str(self.root),
                  argv=["{input}","{output}"])
        with patch.object(providers,"find_tool",return_value="ffmpeg"),patch.object(providers.subprocess,"run",side_effect=fail):
            with self.assertRaisesRegex(ValueError,"timed out.*diagnostic before timeout"):
                providers.cli(spec,self.root/"source.mp4",self.root/"result.mp4",(160,96),Fraction(24),8)
        self.assertIn("diagnostic before timeout",(self.root/"result.cli.log").read_text())

    def test_generic_cli_manifest_and_media_contract(self):
        root=catalog.home()/"workflows"
        root.mkdir(parents=True)
        weight=self.root/"fixture.weights"
        weight.write_bytes(b"fixture")
        script=self.root/"fixture.py"
        script.write_text('import sys,subprocess\n'
            'src,out,w,h=sys.argv[1:]\n'
            'subprocess.run(["ffmpeg","-v","error","-i",src,"-vf",f"scale={w}:{h}",'
            '"-an","-c:v","libx264","-threads","1",out],check=True)\n')
        spec=dict(task="restore",runtime="cli",model="fixture",revision="v1",weights=[str(weight)],
            weight_hashes={str(weight):catalog.digest(weight)},python=sys.executable,
            script=str(script),cwd=str(self.root),device="cpu",min_ram_mib=1024,
            argv=["{input}","{output}","{width}","{height}"])
        manifest=root/"fixture.json"
        manifest.write_text(json.dumps(spec))
        self.assertIn("fixture",catalog.workflows())
        source=self.root/"video.mp4"
        media.ff("-f","lavfi","-i","testsrc2=s=160x96:r=24000/1001:d=0.5","-c:v","libx264","-threads","1",source)
        from fractions import Fraction
        rate=Fraction(24000,1001)
        count=media.info(source)["frames"]
        out=self.root/"out.mp4"
        with patch.object(providers,"admission"):
            row=catalog.discover(hashes=True)["fixture"]
            self.assertTrue(row["configured"])
            info=providers.workflow(row,source,out,(320,192),rate,count)
        self.assertEqual(info["frames"],count)
        self.assertEqual(info["fps"],str(rate))
        self.assertEqual(info["size"],[320,192])
        weight.write_bytes(b"changed")
        self.assertFalse(catalog.discover(hashes=True)["fixture"]["configured"])
        spec["argv"].append("{input.__class__}")
        manifest.write_text(json.dumps(spec))
        self.assertNotIn("fixture",catalog.workflows())


if __name__=="__main__":
    unittest.main()
