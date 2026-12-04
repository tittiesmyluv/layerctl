"""St1b: subparsers 化の振る舞いを pin する。デバイス非接触。

- --state はサブコマンドの前でも後でも同じ値が _setup に渡る
- 引数なしは TUI (ui) へ落ちる / will 無しなら案内のみ
- 未知サブコマンドは非ゼロ終了 (_setup / load に到達しない)
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))
from layerctl import tui  # noqa: E402


class TestStatePosition(unittest.TestCase):
    def _captured_setup_arg(self, argv):
        seen = []
        with mock.patch.object(tui, "_setup",
                               side_effect=(lambda s: seen.append(s))), \
             mock.patch.object(tui, "load", return_value=None):
            tui.main(list(argv))
        self.assertEqual(len(seen), 1)
        return seen[0]

    def test_state_before_subcommand(self):
        d = tempfile.mkdtemp()
        self.assertEqual(self._captured_setup_arg(["--state", d, "profile"]), d)

    def test_state_after_subcommand(self):
        d = tempfile.mkdtemp()
        self.assertEqual(self._captured_setup_arg(["profile", "--state", d]), d)

    def test_same_target_both_positions(self):
        d = tempfile.mkdtemp()
        self.assertEqual(self._captured_setup_arg(["--state", d, "profile"]),
                         self._captured_setup_arg(["profile", "--state", d]))


class TestTuiFallthrough(unittest.TestCase):
    def test_no_args_enters_ui(self):
        with mock.patch.object(tui, "_setup"), \
             mock.patch.object(tui, "load", return_value=[]), \
             mock.patch.object(tui, "ui") as ui:
            tui.main([])
        ui.assert_called_once()

    def test_will_missing_shows_hint_instead_of_ui(self):
        with mock.patch.object(tui, "_setup"), \
             mock.patch.object(tui, "load", return_value=None), \
             mock.patch.object(tui, "ui") as ui:
            tui.main([])
        ui.assert_not_called()


class TestUnknownCommand(unittest.TestCase):
    def test_unknown_exits_nonzero_without_setup(self):
        with mock.patch.object(tui, "_setup") as st, \
             mock.patch.object(tui, "load") as ld:
            with self.assertRaises(SystemExit) as cm:
                tui.main(["bogus"])
            self.assertNotEqual(cm.exception.code, 0)
        st.assert_not_called()
        ld.assert_not_called()


if __name__ == "__main__":
    unittest.main()
