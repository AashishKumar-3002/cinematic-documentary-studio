import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from studio_backend import benchmark
from studio_backend.adapters import comfy


class WorkflowTests(unittest.TestCase):
    def test_named_only(self):
        with self.assertRaises(ValueError):
            comfy.manifest("../unknown", {})

    def test_job_retry_and_multishot(self):
        prompts = []
        class Server(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, value):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(value if isinstance(value, bytes) else json.dumps(value).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompts.append(body["prompt"]["1"]["inputs"])
                self.reply({"prompt_id": "test"})

            def do_GET(self):
                if self.path.startswith("/history/"):
                    item = dict(filename="result.mp4", subfolder="", type="output")
                    self.reply({"test": dict(status=dict(status_str="success"), outputs={"2":{"images":[item]}})})
                else:
                    self.reply((folder / ("drift.mp4" if len(prompts)==1 else "action.mp4")).read_bytes())

        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Server) as server:
            folder = Path(tmp)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            for filename, source in [("drift", "nullsrc=s=320x192:r=24,geq=lum=100+N:cb=128:cr=128"),
                                     ("action", "testsrc2=s=320x192:r=24")]:
                benchmark.ff("-f","lavfi","-i",source,"-frames:v",49,"-c:v","libx264",folder/(filename+".mp4"))
            bindings = {k:["1",k] for k in ("prompt","seed","frames")}
            data = dict(roles=["cinematic"], quality="preview", bindings=bindings, output="2",
                        graph={"1":{"inputs":dict.fromkeys(bindings)}, "2":{"inputs":{}}})
            (folder/"demo.json").write_text(json.dumps(data))
            out = folder / "out"
            with patch.dict(os.environ, RUSHES_COMFY_WORKFLOWS=tmp, RUSHES_COMFY_PORT=str(server.server_port)):
                benchmark.main(["--neural","--workflow","demo","--attempts","2","--shot","tram advances",
                                "--shot","tram departs","--out",str(out)])
            report = json.loads((out/"benchmark.json").read_text())
            self.assertEqual(report["state"], "completed_draft", report)
            self.assertEqual(len(prompts), 3)
            self.assertIn("progressing", prompts[1]["prompt"])
            self.assertNotEqual(prompts[0]["seed"], prompts[1]["seed"])
            self.assertTrue((out/"master.mp4").is_file())
