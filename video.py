"""Cross-platform local video entry point. ltx_ready.py remains compatible."""
import sys


def main():
    if sys.argv[1:2] == ["finish"]:
        from studio_backend.finishing.__main__ import main as finish
        return finish(sys.argv[2:])
    if sys.argv[1:2] == ["voices"]:
        from tools.neural_voice import main as voices
        return voices(sys.argv[2:])
    if sys.argv[1:2] in (["hybrid"],["enhance"],["produce"],["longform"]):
        from tools.runtime.ltx_ready import ENV, PYTHON, isolated_env
        from pathlib import Path
        if PYTHON.is_file() and Path(sys.prefix).resolve() != ENV.resolve():
            import subprocess
            return subprocess.call([str(PYTHON), "-Es", __file__, *sys.argv[1:]], env=isolated_env())
        if sys.argv[1]=="longform":
            from tools.episode import main as longform
            return longform(sys.argv[2:])
        if sys.argv[1]=="produce":
            from tools.video_job import main as produce
            return produce(sys.argv[2:])
        if sys.argv[1]=="enhance":
            from tools.enhance import main as enhance
            return enhance(sys.argv[2:])
        from tools.hybrid import main as hybrid
        return hybrid(sys.argv[2:])
    if sys.argv[1:2] in (["assemble"], ["direct"], ["lipsync"], ["cinema"]):
        from importlib.util import find_spec
        if not all(find_spec(name) for name in ("numpy", "PIL")):
            from tools.runtime.ltx_ready import PYTHON, isolated_env
            import subprocess
            if PYTHON.exists() and str(PYTHON) != sys.executable:
                return subprocess.call([str(PYTHON), "-Es", __file__, *sys.argv[1:]], env=isolated_env())
            raise SystemExit("Use a Python environment with NumPy and Pillow.")
        if sys.argv[1] == "cinema":
            from tools.cine_edit import main as cinema
            return cinema(sys.argv[2:])
        if sys.argv[1] == "lipsync":
            from tools.video_lipsync import main as lipsync
            return lipsync(sys.argv[2:])
        if sys.argv[1] == "direct":
            from tools.story_direct import main as direct
            return direct(sys.argv[2:])
        from tools.video_assembly import main as assemble
        return assemble(sys.argv[2:])
    from tools.runtime.ltx_ready import main as run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
