"""Offline catalogue, install, task isolation and media contract tests."""
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import ltx_ready as ready
from tools import local_cut, local_video_ai, ltx_pin, native_mlx, video_catalog as catalog, video_download

MAC = dict(os="Darwin", device="mps", arch="arm64", ram_mib=16384)
WIN = dict(os="Windows", device="cuda", arch="AMD64", ram_mib=16384, vram_mib=4096)


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.data = catalog.load()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_device_matrix_and_priority(self):
        for device in [MAC, dict(MAC, available_mib=32, pressure="critical")]:
            for role in ("cinematic", "animation", "sync-audio", "image-to-video"):
                first = catalog.rank(self.data, device, role)[0]
                self.assertEqual((first["adapter"],first["bits"]), ("mlx-native",4))
                self.assertTrue(first["approval_required"])
        self.assertEqual(catalog.rank(self.data, dict(MAC,ram_mib=32768), "cinematic")[0]["bits"], 8)
        for device in [WIN, MAC]:
            self.assertEqual(catalog.rank(self.data,device,"preview")[0]["model"], "ltx098-2b-distilled")
        self.assertEqual(catalog.rank(self.data,WIN,"sync-audio"), [])
        self.assertFalse(catalog.rank(self.data,WIN,"preview",8))
        with patch("importlib.util.find_spec",return_value=object()):
            self.assertEqual(catalog.rank(self.data,WIN,"preview")[0]["bits"], 4)
            desktop = dict(WIN, ram_mib=98304, vram_mib=24576)
            self.assertEqual(catalog.rank(self.data,desktop,"sync-audio")[0]["adapter"], "ltx2")
        with patch("importlib.util.find_spec",return_value=None):
            self.assertIn("nf4",catalog.rank(self.data,WIN,"preview",4)[0]["runtime_setup"])
        self.assertFalse(any(m["adapter"] == "mlx-native" for m in catalog.rank(self.data,WIN,"cinematic")))

    def test_policy_is_data(self):
        recipe = self.data["models"][-1]
        recipe.update(id="my-bundle", repo="publisher/video")
        recipe["rank"]["preview"] = 105
        path = self.root/"new.json"
        path.write_text(json.dumps(self.data))
        self.assertEqual(catalog.rank(catalog.load(path), MAC, "preview")[0]["model"], "my-bundle")
        for key, bad in [("revision","main"), ("id","../unsafe"), ("repo","other/../bad")]:
            with self.subTest(key=key):
                path.write_text(json.dumps(dict(self.data,models=[dict(recipe,**{key:bad})])))
                with self.assertRaises(ValueError):
                    catalog.load(path)

    def test_hub_search_expands_draft_without_remote_code(self):
        index = self.root / "model_index.json"
        index.write_text(json.dumps(dict(local_video_ai.COMPONENTS,_class_name="LTXPipeline")))
        model = NS(id="example/future-video", library_name="diffusers", sha="a"*40,
                   downloads=10, tags=["license:apache-2.0","text-to-video"], pipeline_tag="text-to-video")
        files = ["model_index.json","LICENSE","scheduler/scheduler_config.json","tokenizer/tokenizer_config.json"]
        files += [d+"/"+f for d in ("text_encoder","transformer","vae")
                  for f in ("config.json","model.safetensors")]
        model.siblings = [NS(rfilename=n,size=1024) for n in files]
        def metadata(repo, **kwargs):
            if repo != model.id:
                raise OSError("offline")
            return model
        api = NS(list_models=lambda **kw: [model] if kw["pipeline_tag"]=="text-to-video" else [],
                 model_info=metadata)
        with patch.dict(sys.modules, huggingface_hub=NS(hf_hub_download=lambda **kw:str(index))):
            report,draft = catalog.sync(self.data,api)
            self.assertEqual(len(draft["models"]),len(self.data["models"])+1)
            self.assertEqual(draft["models"][-1]["revision"],model.sha)
            self.assertEqual(report["new_candidates"],[draft["models"][-1]["id"]])
            self.assertNotIn("sync-audio",draft["models"][-1]["rank"])
            model.siblings.append(NS(rfilename="pipeline.py",size=2))
            self.assertEqual(catalog.sync(self.data,api)[0]["new_candidates"],[])

    def test_live_index_activates_wan_and_preserves_revisions(self):
        from tools import video_models
        from studio_backend.service import Studio
        repo = "publisher/new-video"
        manifest = dict(video_models.WAN, _class_name="WanPipeline", expand_timesteps=True,
                        transformer_2=[None,None])
        index = self.root / "manifest.json"
        index.write_text(json.dumps(manifest))
        files = [NS(rfilename=n,size=1024) for n in ("model_index.json", "README.md",
                 "scheduler/scheduler_config.json","tokenizer/tokenizer_config.json")]
        for d, gib in (("text_encoder",11),("transformer",20),("vae",3)):
            files.extend([NS(rfilename=d+"/config.json",size=1024),
                          NS(rfilename=d+"/model.safetensors",size=gib<<30)])
        model = NS(id=repo, library_name="diffusers", sha="a"*40, downloads=55,
                   tags=["license:apache-2.0","text-to-video","image-to-video"],
                   pipeline_tag="text-to-video", siblings=files, gated=False)
        unknown = NS(id="other/new-architecture", library_name="other", sha="b"*40, downloads=100,
                     tags=["license:apache-2.0","image-to-video"],pipeline_tag="image-to-video")
        query_log = []
        def listing(**kw):
            query_log.append(kw)
            return [model, unknown] if kw.get("pipeline_tag") in ("text-to-video","image-to-video") else []
        def info(name, **kw):
            if name == repo:
                return model
            raise OSError("offline")
        hub = NS(list_models=listing, model_info=info)
        env = dict(STUDIO_LTX_ROOT=str(self.root))
        with patch.dict(os.environ,env), patch.dict(sys.modules,huggingface_hub=NS(hf_hub_download=lambda **kw:index)):
            offline = catalog.load()
            report,draft = catalog.sync(offline,hub,searches=["new"],repos=[repo])
            self.assertTrue(any(q.get("sort") == "last_modified" for q in query_log))
            self.assertTrue(any(q.get("search") == "new" for q in query_log))
            candidate = draft["models"][-1]
            self.assertEqual(candidate["repo"], repo)
            self.assertEqual(candidate["tasks"], ["image-to-video", "text-to-video"])
            self.assertEqual(candidate["preview_size"], [832,480])
            row = next(r for r in report["index"] if r["repo"] == repo)
            self.assertEqual(row["tasks"], ["image-to-video","text-to-video"])
            self.assertEqual(row["supported_tasks"], ["image-to-video", "text-to-video"])
            self.assertEqual(next(r for r in report["index"] if r["repo"]==unknown.id)["status"],"index-only")
            self.assertFalse(catalog.entry(candidate["id"]))
            # Exercise the public CLI; a refresh must activate candidates without
            # downloading, installing, or touching a pin.
            import io
            from contextlib import redirect_stdout
            import psutil
            gpu = dict(WIN,ram_mib=65536,vram_mib=24576)
            with patch.dict(sys.modules,huggingface_hub=NS(HfApi=lambda **kw:hub,
                              hf_hub_download=lambda **kw:index)), \
                 patch.object(ready,"ROOT",self.root), patch.object(ready,"BASE",self.root), \
                 patch.object(ready,"bootstrap",return_value=None), patch.object(os,"chdir"), \
                 patch.object(ltx_pin,"runtime",return_value=gpu), \
                 patch.object(psutil,"virtual_memory",return_value=NS(total=65536<<20)), \
                 patch.object(sys,"argv",["video.py","catalog","--online","--repo",repo]), \
                 redirect_stdout(io.StringIO()):
                self.assertEqual(ready.main(),0)
            self.assertTrue(catalog.index_path().is_file())
            self.assertEqual(catalog.entry(candidate["id"]),candidate)
            gpu = dict(WIN,ram_mib=65536,vram_mib=24576)
            self.assertIn(candidate["id"],[r["model"] for r in catalog.rank(catalog.load(),gpu,"cinematic")])
            self.assertNotIn(candidate["id"],[r["model"] for r in catalog.rank(catalog.load(),WIN,"cinematic")])
            self.assertIn(candidate["id"],[r["model"] for r in catalog.rank(catalog.load(),gpu,"image-to-video")])
            self.assertFalse((self.root/candidate["id"]).exists())
            backend = Studio(self.root/"state").model_catalog("cinematic")
            self.assertIn(candidate["id"],[m["id"] for m in backend["models"]])
            self.assertEqual(backend["index"]["candidates"],1)
            model.sha = "c"*40
            report,draft = catalog.sync(catalog.load(),hub,repos=[repo])
            catalog.persist(catalog.load(),report,draft)
            self.assertEqual(catalog.entry(candidate["id"]), candidate)
            self.assertEqual(len(catalog.snapshot()["models"]), 2)
            previous = catalog.index_path().read_bytes()
            unavailable = NS(list_models=lambda **kw: (_ for _ in ()).throw(OSError()),
                             model_info=lambda *a,**kw: (_ for _ in ()).throw(OSError()))
            with self.assertRaisesRegex(ValueError,"offline catalogue"):
                catalog.sync(catalog.load(),unavailable)
            self.assertEqual(catalog.index_path().read_bytes(),previous)
            manifest["transformer_2"] = video_models.WAN["transformer"]
            index.write_text(json.dumps(manifest))
            model.sha = "d"*40
            report,draft = catalog.sync(catalog.load(),hub,repos=[repo])
            self.assertEqual(report["new_candidates"],[])
            self.assertEqual(next(r for r in report["index"] if r["repo"]==repo)["status"],"index-only")

    def test_download_revision_and_no_code(self):
        model = self.data["models"][2]
        for name in ("pipeline.py","text_encoder/model.safetensors","vae/../../bad","config.pkl","model.bin"):
            self.assertFalse(video_download.selected(model,name))
        api = NS(model_info=lambda *a,**k:NS(sha="d"*40))
        with patch.dict(sys.modules, huggingface_hub=NS(HfApi=lambda:api,hf_hub_download=None)):
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                video_download.install(self.root,model,self.data)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_pin_isolation(self):
        report = dict(exit_code=0, stream={"nb_read_frames":"9"}, seconds=5, bits=4)
        def pin(role):
            take = dict(model=role, device="mps",steps=8,chunk=9,role=role,bits=4)
            receipt = dict(device="mps",model=dict(name=role,sha256="digest"),
                           job=dict(frames=9,size=[320,192],take=take))
            ltx_pin.save(self.root,dict(report,role=role),receipt,MAC)
        pin("preview")
        pin("cinematic")
        with self.assertRaises(ValueError):
            pin("sync-audio")
        with self.assertRaises(ValueError):
            pin("image-to-video")
        with patch.object(ltx_pin,"runtime",return_value=MAC):
            for role in ("preview","cinematic"):
                result,_ = ltx_pin.resolve(self.root,dict(role=role))
                self.assertEqual((result["model"],result["bits"]), (role,4))
            with self.assertRaises(ValueError):
                ltx_pin.resolve(self.root,dict(bits=8))
            with self.assertRaises(ValueError):
                ltx_pin.resolve(self.root,dict(role="sync-audio"))

    def test_benchmark_role_and_speed(self):
        slow = dict(seconds=30, preview_size=[320,192], priority=99)
        fast = dict(seconds=10, preview_size=[320,192], priority=45)
        self.assertLess(catalog.compare(slow,"cinematic"),catalog.compare(fast,"cinematic"))
        self.assertLess(catalog.compare(fast,"preview"),catalog.compare(slow,"preview"))
        row = dict(model="ltx098-2b-distilled",device="cuda",backend="ltx")
        ready.configure(row,"image-to-video",16)
        job = ready.benchmark_job(row)
        self.assertEqual(job["take"]["first"],"reference.png")
        self.assertEqual(job["take"]["steps"],8)
        self.assertEqual(ready.benchmark_job(row, True)["take"]["steps"],8)

    def test_package_cli_and_online_sizes(self):
        import io
        from contextlib import redirect_stdout
        import psutil
        for bits, ram in [(4, 16384), (8, 32768)]:
            mac = dict(MAC, ram_mib=ram)
            choice = catalog.rank(self.data, mac, "cinematic", bits)[0]
            self.assertEqual(choice["package"], "distilled")
            self.assertLess(choice["disk_gib"], choice["full_disk_gib"])
            recipe = catalog.entry(choice["model"])
            files = [NS(rfilename=n, size=32) for n in native_mlx.REQUIRED]
            files.extend(NS(rfilename=n, size=10**10) for n in recipe["full_only"])
            def info(repo, **kwargs):
                if repo != recipe["repo"]:
                    raise ValueError("other repo")
                return NS(sha=recipe["revision"], siblings=files, pipeline_tag="text-to-video", tags=[])
            api = NS(model_info=info, list_models=lambda **kw: [])
            hub = NS(HfApi=lambda:api, hf_hub_download=None)
            with patch.dict(sys.modules, huggingface_hub=hub), patch.dict(os.environ), \
                    patch.object(ready, "ROOT", self.root), patch.object(ready, "BASE", self.root), \
                    patch.object(ready, "bootstrap", return_value=None), patch.object(os, "chdir"), \
                    patch.object(ltx_pin, "runtime", return_value=mac), \
                    patch.object(psutil, "virtual_memory", return_value=NS(total=ram<<20)):
                update = catalog.sync(self.data, api)[0]["updates"][0]
                self.assertEqual(update["full_bytes"] - update["bytes"], 2*10**10)
                for package, field in [("distilled","bytes"), ("full","full_bytes")]:
                    args = ["video.py","install","--bits",str(bits),"--dry-run","--package",package]
                    with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(ready.main(), 0)
                    report, _ = json.JSONDecoder().raw_decode(output.getvalue())
                    self.assertEqual(report["download_plan"]["download_bytes"], update[field])
                    self.assertFalse((self.root/recipe["id"]).exists())
                files[:] = [f for f in files if f.rfilename != "spatial_upscaler_x2_v1_0.safetensors"]
                with self.assertRaisesRegex(ValueError, "spatial_upscaler"):
                    ready.install(recipe["id"], dry_run=True)
        with self.assertRaisesRegex(ValueError, "selectable"):
            ready.install("compact-095", package="full", dry_run=True)

    def test_native_install_discover_benchmark_and_reuse(self):
        from contextlib import nullcontext
        from tools import video_registry
        model = catalog.rank(self.data,MAC,"sync-audio",4)[0]
        recipe = catalog.entry(model["model"])
        expected = ["LICENSE","transformer-distilled.safetensors","connector.safetensors",
            "text_encoder.safetensors","audio_vae.safetensors","vocoder.safetensors","tokenizer.json",
            "tokenizer_config.json","vae_decoder_av.safetensors","vae_decoder_conv.safetensors",
            "split_model.json","embedded_config.json","quantize_config.json","text_encoder_config.json",
            "vae_encoder_av.safetensors","vae_encoder_conv.safetensors","spatial_upscaler_x2_v1_0.safetensors",
            "temporal_upscaler_x2_v1_0.safetensors","duration_head.safetensors","chat_template.jinja"]
        extra = ["transformer-dev.safetensors", "ltx-2.5-22b-distilled-lora-450-bf16.safetensors"]
        files = [NS(rfilename=f,size=2) for f in expected + extra + ["unsafe.py","other.bin"]]
        def metadata(repo,revision,files_metadata):
            self.assertEqual((repo,revision),(recipe["repo"],recipe["revision"]))
            return NS(sha=revision,siblings=files)
        downloads = []
        def download(repo_id,filename,revision,local_dir):
            downloads.append(filename)
            path = local_dir/filename
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"{}")
            return path
        hub = NS(HfApi=lambda:NS(model_info=metadata),hf_hub_download=download)
        tensors = NS(safe_open=lambda *a,**kw:nullcontext(NS(keys=lambda:["data"])))
        torch = NS(cuda=NS(is_available=lambda:False), backends=NS(mps=NS(is_available=lambda:True)),__version__="fixture")
        mem = dict(ram_mib=16384,pressure="normal",available_mib=9000)
        report = dict(recommendations=[model])
        report["recommendations"][0]["runtime_setup"] = None
        def render(row, folder):
            job = ready.benchmark_job(row)
            info = local_video_ai.metadata(row["model"], True)
            receipt = dict(job=job,device="mps",model=info)
            (folder/"render").mkdir()
            (folder/"render/generation.json").write_text(json.dumps(receipt))
            row.update(exit_code=0,seconds=5,stream=dict(nb_read_frames="25"),benchmark_frames=25,
                       audio=dict(verified=True),sampled_tree_peak_mib=3000)
        with patch.dict(sys.modules, torch=torch, huggingface_hub=hub, safetensors=tensors), \
                patch.dict(os.environ,STUDIO_LTX_ROOT=str(self.root),STUDIO_MODEL_DIRS=""), \
                patch.object(ready,"ROOT",self.root), patch.object(ltx_pin,"runtime",return_value=MAC), \
                patch.object(native_mlx,"executable",return_value=sys.executable), \
                patch.object(native_mlx.ltx_resources,"snapshot",return_value=mem), \
                patch("platform.machine",return_value="arm64"), patch("platform.system",return_value="Darwin"), \
                patch.object(shutil,"which",return_value="fixture"), \
                patch.object(shutil,"disk_usage",return_value=NS(free=100<<30)), \
                patch.object(ready,"benchmark",side_effect=render) as bench:
            name = recipe["id"]
            target = self.root / name
            with patch.object(shutil, "disk_usage", return_value=NS(free=3<<30)):
                ready.install(name, dry_run=True, reviewed=False, report=report)
                plan = report["download_plan"]
                self.assertEqual(plan["download_bytes"], 2*len(expected))
                self.assertFalse(plan["sufficient_disk"])
                self.assertCountEqual(plan["excluded_files"], extra)
                with self.assertRaisesRegex(ValueError, "Insufficient disk"):
                    ready.install(name)
                self.assertFalse(downloads)
                self.assertFalse(target.exists())
            ready.auto(report,self.root,True,True,role="sync-audio",bits=4)
            self.assertEqual(report["pinned"],recipe["id"])
            self.assertCountEqual(downloads,expected)
            self.assertEqual(video_registry.kind(self.root/recipe["id"]),"mlx-native")
            self.assertEqual(local_video_ai.inventory()[0]["backend"],"mlx-native")
            downloads.clear()
            before = native_mlx.inspect_pack(target,recipe,True)
            self.assertEqual(before["package"], "distilled")
            ready.install(name, package="full", dry_run=True, reviewed=False, report=report)
            self.assertEqual(report["download_plan"]["download_bytes"], 4)
            self.assertEqual(report["download_plan"]["reused_bytes"], 2*len(expected))
            with self.assertRaisesRegex(ValueError, "reviewed-licenses"):
                ready.install(name, package="full", reviewed=False)
            self.assertFalse(downloads)
            link = os.link
            def fail_second_link(source, destination):
                if (target/extra[0]).exists():
                    raise OSError("link failed")
                link(source, destination)
            with patch.object(os, "link", side_effect=fail_second_link), self.assertRaises(OSError):
                ready.install(name, package="full")
            self.assertFalse(any((target/f).exists() for f in extra))
            self.assertEqual(native_mlx.inspect_pack(target,recipe,True), before)
            downloads.clear()
            with patch.object(shutil, "disk_usage", return_value=NS(free=(3<<30)+4)):
                ready.install(name, package="full")
            self.assertCountEqual(downloads, extra)
            downloads.clear()
            after = native_mlx.inspect_pack(target,recipe,True)
            self.assertEqual(after["package"], "full")
            self.assertEqual(before["sha256"], after["sha256"])
            with patch.dict(sys.modules, huggingface_hub=None):
                ready.install(name, package="full", reviewed=False)
                ready.install(name, reviewed=False)
            other = {}
            ready.auto(other,self.root,False,False,role="sync-audio",bits=4)
            self.assertEqual(other["reused"],recipe["id"])
            self.assertFalse(downloads)
            bench.assert_called_once()
            fresh = self.root/"fresh"
            fresh.mkdir()
            video_download.install(fresh, recipe, self.data, package="full")
            self.assertCountEqual(downloads, expected + extra)
            self.assertEqual(native_mlx.inspect_pack(fresh/name, recipe, False)["package"], "full")

    def test_managed_launcher_relocation_and_legacy_pin(self):
        recipe = self.data["models"][0]
        pack = self.root / recipe["id"]
        pack.mkdir()
        for name in native_mlx.REQUIRED:
            (pack / name).write_bytes(b"weights")
        (pack / "studio-source.json").write_text(json.dumps(dict(
            repo=recipe["repo"], adapter="mlx-native", revisions={recipe["repo"]:recipe["revision"]})))
        identities = []
        for checkout in ("first", "second"):
            home = self.root / checkout / ".venv-ltx-mlx"
            cli = home / "bin/ltx-2-mlx"
            cli.parent.mkdir(parents=True)
            cli.write_bytes(f"#!{home}/bin/python\nimport ltx_pipelines_mlx\n".encode())
            with patch.object(native_mlx, "HOME", home), patch.object(native_mlx, "executable", return_value=str(cli)):
                identities.append(native_mlx.inspect_pack(pack, recipe, True))
                if checkout == "second":
                    (pack / "transformer-distilled.safetensors").write_bytes(b"changed")
                    changed = native_mlx.inspect_pack(pack, recipe, True)
        self.assertEqual(identities[0]["sha256"], identities[1]["sha256"])
        self.assertNotEqual(identities[0]["legacy_sha256"], identities[1]["legacy_sha256"])
        self.assertNotEqual(changed["sha256"], identities[1]["sha256"])
        with patch.object(ltx_pin, "resolve", return_value=({"model":recipe["id"]}, identities[1]["legacy_sha256"])), \
                patch.object(local_video_ai, "model_root", return_value=self.root), \
                patch.object(local_video_ai, "metadata", return_value=identities[1]):
            _, result = local_video_ai.resolved_model({"role":"cinematic"})
            self.assertEqual(result["sha256"], identities[1]["legacy_sha256"])

    def test_native_worker_no_desktop(self):
        model = self.data["models"][0]
        with patch("platform.system",return_value="Darwin"), patch("platform.machine",return_value="arm64"), \
                patch.object(native_mlx,"executable",return_value="/app/ltx-2-mlx"), \
                patch.object(native_mlx.ltx_resources,"snapshot",return_value=dict(
                    ram_mib=16384, available_mib=9000, pressure="normal")), \
                patch.object(local_cut,"verify"), patch.object(subprocess,"run") as run:
            native_mlx.render(self.root,model,dict(prompt="a moving door"),self.root,self.root,
                              [512,320],25,Fraction(24))
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[0],"/app/ltx-2-mlx")
            self.assertIn("--low-ram",cmd)
            self.assertIn("--distilled",cmd)
            self.assertEqual(run.call_args.kwargs["env"]["HF_HUB_OFFLINE"],"1")
            self.assertNotIn("HF_TOKEN",run.call_args.kwargs["env"])

    def test_never_silently_substitute_audio_or_bits(self):
        row = dict(model="compact-095",device="mps",backend="ltx")
        for role, bits in (("sync-audio",0),("cinematic",4)):
            with self.assertRaises(ValueError):
                ready.configure(row,role,bits)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_audio_and_master(self):
        folder = self.root / "build/local"
        folder.mkdir(parents=True)
        fps = Fraction(24)
        for i,sound in enumerate(["sine=frequency=440:sample_rate=48000","anullsrc=r=48000:cl=stereo"]):
            path = folder/f"shot-{i:06}.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x192:rate=24",
                            "-f","lavfi","-i",sound,"-t","1","-c:v","libx264","-c:a","aac",str(path)],check=True)
            if i:
                with self.assertRaisesRegex(ValueError,"silent"):
                    native_mlx.check_audio(path, fps,24)
            else:
                self.assertTrue(native_mlx.check_audio(path,fps,24)["verified"])
        shots = [{"in":0,"out":24},{"in":24,"out":48}]
        for cfg in ("silent","generated"):
            plan = dict(shots=shots,delivery=dict(audio=cfg),frames=48)
            with tempfile.TemporaryDirectory(dir=folder) as temp, patch.object(local_cut, "evidence",return_value=[]):
                local_cut.conform(self.root,plan,None,fps,Path(temp))
                master = self.root / local_cut.MASTER
                audio = local_cut.run("ffprobe","-select_streams","a:0","-show_entries","stream=index",
                                      "-of","csv=p=0",master)
                self.assertEqual(bool(audio.strip()),cfg=="generated")
                if cfg=="generated":
                    native_mlx.check_audio(master,fps,48)
