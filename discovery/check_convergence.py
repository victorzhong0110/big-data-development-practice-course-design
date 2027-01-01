"""Run independent test processes so import stubs cannot leak between suites."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
           PYTHONPATH=os.pathsep.join(str(ROOT/d) for d in (".","discovery","stability","adaptive","roles","research")))


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, env=env, check=True)


if __name__ == "__main__":
    py = sys.executable
    run(py, "stability/check_loader_sources.py")
    run(py, "-m", "unittest", "test_loader_guard")
    run(py, "-m", "unittest", "test_loader_native", "test_reader_lifetime", "test_checked_replay",
        "test_replay_preflight", "test_paired_cost", "test_w_only")
    run(py, "-m", "unittest", "test_local_preview", "test_convergence")
    run(py, "-m", "unittest", "test_browser.TestRenderer", cwd=ROOT/"discovery/browser")
    run("node", "discovery/browser/smoke.cjs")
    # No weights are loaded. The native integration uses a deterministic scorer.
    run(py, "-c", """import sys, types, unittest
sys.modules["lightgbm"] = types.ModuleType("lightgbm")
unittest.main(module=None, argv=["tests", "test_unified", "test_native_session", "test_preview", "test_tail"])
""")
    if len(sys.argv) == 2:
        run(py, "discovery/check_archive.py", str(Path(sys.argv[1]).resolve()))
