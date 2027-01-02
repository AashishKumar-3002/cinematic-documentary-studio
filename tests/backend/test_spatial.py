import array
import math
import shutil
import subprocess
import unittest

from pydantic import ValidationError
from studio_backend.contracts import SpatialOptions
from studio_backend.adapters.spatial import spatial_filter


class SpatialTests(unittest.TestCase):
    def test_invalid_position(self):
        for data in ({"pan_start": 2}, {"distance_end_m": 0}, {"pan_end": float("nan")}):
            with self.assertRaises(ValidationError):
                SpatialOptions(**data)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_moving_point_source(self):
        def rms(spatial):
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=2", "-af", spatial_filter(spatial, 2),
                "-f", "f32le", "-"])
            samples = array.array("f", raw)
            def window(start, end):
                return [math.sqrt(sum(v*v for v in samples[2*start+c:2*end:2])/(end-start)) for c in (0,1)]
            return window(0,4800), window(91200,96000)
        first, last = rms(SpatialOptions(pan_start=-1, pan_end=1))
        self.assertGreater(first[0], first[1]*10)
        self.assertGreater(last[1], last[0]*10)
        first, last = rms(SpatialOptions(distance_start_m=1, distance_end_m=10))
        self.assertGreater(first[0], last[0]*5)
        self.assertAlmostEqual(last[0], last[1], places=5)
        first, last = rms(SpatialOptions(pan_start=-1))
        self.assertGreater(first[0], .01)
        self.assertGreater(last[0], .01)
        self.assertLess(max(first[1], last[1]), 1e-5)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_spatial_remix_keeps_picture(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from studio_backend.adapters.operations import sound
        from studio_backend.contracts import SoundOptions, SoundLayer
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source, track = folder/"source.mp4", folder/"track.wav"
            def ff(*args):
                return subprocess.check_output(["ffmpeg", "-v", "error", *map(str,args)])
            ff("-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=3", "-f", "lavfi", "-i",
               "anullsrc=r=48000:cl=mono", "-t", 3, "-c:v", "libx264", "-c:a", "aac", source)
            ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2", track)
            opt = SoundOptions(layers=[SoundLayer(label="effect", start=.5, duration=2,
                spatial=SpatialOptions(pan_start=-1, pan_end=1))])
            sound(folder, {"sound":opt.model_dump()}, [source, track])
            output = folder/"generated.mp4"
            def picture(path):
                return ff("-i",path,"-map","0:v:0","-c","copy","-f","hash","-")
            self.assertEqual(picture(source), picture(output))
            raw = ff("-i",output,"-map","0:a:0","-f","f32le","-")
            samples = array.array("f",raw)
            def rms(start,end,c):
                a,b = round(start*48000),round(end*48000)
                return math.sqrt(sum(v*v for v in samples[2*a+c:2*b:2])/(b-a))
            self.assertLess(rms(.1,.3,0), .001)
            self.assertGreater(rms(.6,.7,0), rms(.6,.7,1)*4)
            self.assertGreater(rms(2.3,2.4,1), rms(2.3,2.4,0)*4)
