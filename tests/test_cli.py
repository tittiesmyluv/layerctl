"""--help は端末 / state 解決に一切触れないこと (確定事項 a)。

偽 transport は『呼ばれたら落る』。main() が usage を出して普通に帰れば、
detect も getprop も state_dir も通っていない証拠になる。
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from layerctl import tui


def _boom(*_a, **_k):
    raise AssertionError("transport probed during --help")


class TestHelpSideEffectFree(unittest.TestCase):
    def _argv_main(self, flag):
        old = sys.argv
        sys.argv = ["tui.py", flag]
        try:
            return tui.main()
        finally:
            sys.argv = old

    def test_import_starts_from_generic_without_probing(self):
        # import だけで profile が確定しないことの退化防止。端末非接触の
        # generic 出発が初期値 (実機差し替えは _setup の仕事)
        self.assertIsNotNone(tui.PROFILE)
        self.assertIn("generic", tui.PROFILE.__name__)

    def test_help_probes_nothing(self):
        with mock.patch.object(tui.core, "detect", _boom):
            self.assertIsNone(self._argv_main("--help"))

    def test_short_h_also_probes_nothing(self):
        with mock.patch.object(tui.core, "detect", _boom):
            self.assertIsNone(self._argv_main("-h"))


if __name__ == "__main__":
    unittest.main()
