"""python3 -m layerctl が tui.main と同じ経路で生きていることの smoke test。

St1b で shim が `exec python3 -m layerctl "$@"` に変わるため、
`python3 -m layerctl.tui` と同挙動の入口がパッケージ側に必要。
--help は端末非接触 (main 冒頭で return)。
"""
import os
import subprocess
import sys
import unittest


class TestMainModule(unittest.TestCase):
    @staticmethod
    def _run(*args):
        repo_src = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "src")
        env = dict(os.environ)
        env["PYTHONPATH"] = (
            repo_src + os.pathsep + env["PYTHONPATH"]
            if env.get("PYTHONPATH") else repo_src)
        return subprocess.run(
            [sys.executable, "-m", "layerctl", *args],
            capture_output=True, text=True, env=env, timeout=30)

    def test_dash_m_help_exits_zero(self):
        r = self._run("--help")
        self.assertEqual(r.returncode, 0, msg=r.stderr[-500:])
        self.assertIn("usage:", r.stdout)

    def test_entry_matches_tui_module_usage(self):
        repo_src = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "src")
        env = dict(os.environ)
        env["PYTHONPATH"] = (
            repo_src + os.pathsep + env["PYTHONPATH"]
            if env.get("PYTHONPATH") else repo_src)
        ref = subprocess.run(
            [sys.executable, "-m", "layerctl.tui", "--help"],
            capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(ref.stdout, self._run("--help").stdout)


if __name__ == "__main__":
    unittest.main()
