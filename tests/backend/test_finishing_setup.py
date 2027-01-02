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
            for host, expected, device in [(M4,"realesrgan","mps"),(dict(M4,ram_mb=32768),"seedvr2-3b","mps"),(RTX3050,"realesrgan","cuda"),(RTX4090,"seedvr2-3b","cuda")]:
                with patch.object(catalog,"machine",return_value=host):
                    row=setup.plan("cinematic")["selected"]
                    self.assertEqual((row["id"],row["device"]),(expected,device))
            with patch.object(catalog,"machine",return_value=M4):
                self.assertEqual(setup.plan("anime","low")["selected"]["id"],"realesrgan")
                self.assertEqual(setup.plan("anime","balanced")["selected"]["id"],"realesrgan")
                self.assertEqual(setup.plan("anime","quality")["selected"]["id"],"seedvr2-3b")
                self.assertEqual(setup.plan("anime","auto","seedvr2-3b")["selected"]["id"],"seedvr2-3b")
                deferred=next(r for r in setup.plan("anime")["recipes"] if r["id"]=="seedvr2-3b")
                self.assertTrue(deferred["eligible"])
                self.assertEqual(deferred["automatic_preference"],"deprioritized by resource policy")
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

    def managed_fixture(self):
        """Old on-disk manifest, with the real locked argument layout and placeholder weights."""
        recipe=next(r for r in setup.recipes() if r["id"]=="seedvr2-3b")
        root=catalog.home()
        src=root/"sources"/(recipe["id"]+"-"+recipe["revision"][:12])
        models=root/"models"/recipe["id"]
        src.mkdir(parents=True)
        models.mkdir(parents=True)
        script=src/recipe["runtime"]["script"]
        script.write_text("fixture")
        weights={str(models/a["name"]):a["sha256"] for a in recipe["assets"]}
        for path in weights:
            Path(path).write_bytes(b"fixture")
        spec=dict(task="restore",runtime="cli",model=recipe["model"],revision=recipe["revision"],
                  source_revision=recipe["revision"],cwd=str(src),script=str(script),python=sys.executable,
                  weights=list(weights),weight_hashes=weights,env=recipe["env"],
                  argv=[a.replace("{model_dir}",str(models)).replace("{model}",recipe["model"])
                        for a in recipe["argv"]],device="mps",min_ram_mib=8192,total_ram_mib=15360,min_vram_mib=0)
        path=root/"workflows"/"seedvr2-3b.json"
        path.parent.mkdir()
        path.write_text(json.dumps(spec))
        return spec,path

    def test_managed_mps_profiles_preserve_owner_workflows(self):
        spec,path=self.managed_fixture()
        profiles=catalog.managed_profiles("seedvr2-3b",spec,path,M4)
        self.assertEqual([p[0] for p in profiles],["mps-16g-tiled256","mps-16g-tiled128"])
        self.assertEqual([p[2] for p in profiles],[False,True])
        def flag(data,key):
            return data["argv"][data["argv"].index(key)+1]
        for _,data,_ in profiles:
            self.assertEqual(flag(data,"--resolution"),"{short_edge}")
            self.assertEqual(flag(data,"--batch_size"),"5")
            self.assertEqual(flag(data,"--vae_encode_tile_size"),"512")
            self.assertEqual(data["env"],spec["env"])
        self.assertEqual([flag(p[1],"--vae_decode_tile_size") for p in profiles],["256","128"])
        self.assertEqual(flag(profiles[1][1],"--vae_decode_tile_overlap"),"32")
        self.assertEqual(flag(spec,"--vae_decode_tile_size"),"512")
        self.assertEqual(json.loads(path.read_text()),spec)
        self.assertFalse(catalog.managed_profiles("seedvr2-3b",dict(spec,device="cuda"),path,RTX4090))
        self.assertFalse(catalog.managed_profiles("seedvr2-3b",spec,path,dict(M4,ram_mb=32768)))
        self.assertFalse(catalog.managed_profiles("seedvr2-3b",spec,self.root/path.name,M4))
        self.assertFalse(catalog.managed_profiles("seedvr2-3b",dict(spec,argv=spec["argv"]+["--custom"]),path,M4))

    def test_profile_retry_and_pin_exact_execution(self):
        spec,path=self.managed_fixture()
        original_digest=catalog.digest
        def fixture_digest(p):
            return spec["weight_hashes"].get(str(p)) or original_digest(p)
        real_run=subprocess.run
        def run(*args,**kwargs):
            command=args[0]
            if command[0]=="git":
                return subprocess.CompletedProcess(command,0,spec["revision"]+"\n" if "rev-parse" in command else "", "")
            return real_run(*args,**kwargs)
        with patch.object(catalog,"machine",return_value=M4),patch.object(catalog,"digest",side_effect=fixture_digest),patch.object(catalog.subprocess,"run",side_effect=run):
            rows=catalog.discover(hashes=True)
            primary=rows["seedvr2-3b"]
            fallback=primary["oom_fallback"]
            self.assertTrue(primary["configured"])
            self.assertNotEqual(primary["fingerprint"],fallback["fingerprint"])
            self.assertNotEqual(primary["fingerprint"],catalog.identity([fixture_digest(p) for p in primary["files"]]))
            self.assertNotIn("workflow",catalog.public(primary))
            self.assertNotIn("oom_fallback",catalog.public(primary))
            options=FinishingOptions(resolution="source",style="general",faces="off",
                window_frames=8,overlap=2,detect_cuts=False,
                upscaler=ExecutionPolicy(mode="strict",provider="seedvr2-3b"),
                interpolator=ExecutionPolicy(mode="strict",provider="preserve"))
            scope={"test":"representative"}
            source=self.root/"test.mp4"
            source.write_bytes(b"fixture")
            plan={"scope":scope,"source":{"frames":12,"fps":"24"},"source_sha256":catalog.digest(source),
                  "cuts":[],"frames":12,"fps":"24"}
            called=[]
            def render(path,out,desc,opt,a,b,stage,attempt,attempt_no):
                called.append(a["memory_profile"])
                if a["memory_profile"]==primary["memory_profile"]:
                    (stage/"partial").write_text("discard")
                    with director.stage_guard("restore"):
                        raise providers.CLIExecutionError(1,"RuntimeError: MPS backend out of memory (fixture)")
                self.assertFalse((stage/"partial").exists())
                (stage/"master.mp4").write_bytes(b"fixture master")
                return {"events":{},"max_window_frames":12}
            with patch.object(director,"plan",return_value=(plan,[primary],[rows["preserve"]])),patch.object(director,"render_attempt",side_effect=render):
                report=director.finish(source,self.root/"retry",options)
            self.assertEqual(called,["mps-16g-tiled256","mps-16g-tiled128"])
            self.assertEqual(report["status"],"technical_pass")
            self.assertEqual(report["upscaler"]["fingerprint"],fallback["fingerprint"])
            self.assertIn("confirmed accelerator OOM",report["attempts"][0]["retry"])
            self.assertEqual(len(director.qualify(report,options)),1)
            self.assertFalse(catalog.qualified(primary,"general",scope))
            self.assertTrue(catalog.qualified(fallback,"general",scope))
            self.assertEqual(catalog.preferred_profile(primary,"general",scope)["fingerprint"],fallback["fingerprint"])
            self.assertTrue(catalog.eligible(primary,ExecutionPolicy(),scope,"general")[0])
            # Unrelated errors do not trigger retry, even when an OOM warning appears earlier.
            def fail(*args):
                with director.stage_guard("restore"):
                    raise providers.CLIExecutionError(1,"RuntimeError: MPS backend out of memory\nValueError: bad output")
            with patch.object(director,"plan",return_value=(plan,[primary],[rows["preserve"]])),patch.object(director,"render_attempt",side_effect=fail) as execute:
                rejected=director.finish(source,self.root/"reject",options)
            self.assertEqual(rejected["status"],"failed")
            self.assertEqual(execute.call_count,1)

    def test_rejected_restoration_retains_comparison_and_exact_measurements(self):
        root=catalog.home()/"workflows"
        root.mkdir(parents=True)
        weight=self.root/"weight"
        weight.write_bytes(b"fixture")
        script=self.root/"clip.py"
        script.write_text(
            'import sys,subprocess\n'
            'src,out,w,h=sys.argv[1:]\n'
            'subprocess.run(["ffmpeg","-v","error","-i",src,"-vf",'
            'f"scale={w}:{h},drawbox=color=white:t=fill:enable=gte(n\\,5)",'
            '"-an","-c:v","libx264","-threads","1",out],check=True)\n')
        spec=dict(task="restore",runtime="cli",model="fixture",revision="v1",
                  weights=[str(weight)],python=sys.executable,script=str(script),
                  cwd=str(self.root),device="cpu",min_ram_mib=1024,
                  argv=["{input}","{output}","{width}","{height}"])
        (root/"fixture.json").write_text(json.dumps(spec))
        source=self.root/"source.mp4"
        media.ff("-f","lavfi","-i","testsrc2=s=160x96:r=24:d=0.5",
                 "-c:v","libx264","-threads","1",source)
        out=self.root/"rejected"
        options=FinishingOptions(resolution="source",style="general",faces="off",
            window_frames=12,overlap=2,detect_cuts=False,
            upscaler=ExecutionPolicy(mode="strict",provider="fixture"),
            interpolator=ExecutionPolicy(mode="strict",provider="preserve"))
        with patch.object(providers,"admission"):
            report=director.finish(source,out,options)
        self.assertEqual(report["status"],"failed",report)
        attempt=report["attempts"][0]
        self.assertEqual(attempt["status"],"rejected")
        rejection=attempt["quality_rejection"]
        self.assertEqual(rejection["frame"],5)
        self.assertIn("clipping",rejection["violations"])
        self.assertEqual(rejection["violations"]["clipping"]["limit"],.06)
        self.assertGreater(rejection["metrics"]["clipping"],.06)
        self.assertTrue((out/rejection["artifacts"]["source_frame"]).is_file())
        self.assertTrue((out/rejection["artifacts"]["restored_frame"]).is_file())
        comparison=media.info(out/rejection["artifacts"]["comparison"])
        self.assertEqual(comparison["frames"],12)
        self.assertEqual(comparison["size"],[320,96])
        self.assertEqual(comparison["fps"],"24")
        self.assertFalse(comparison["audio"])
        self.assertTrue(attempt["logs"])
        self.assertFalse((out/"master.mp4").exists())
        self.assertFalse(list(out.glob("attempt-*")))
        with self.assertRaises(ValueError):
            director.qualify(report,options)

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
