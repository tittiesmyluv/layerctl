"""layerctl-stat entry point 経由の --dump が届くこと (St1a 楽々検品入口)。

デバイス非接触: detect / dump は mock。「1フレーム出して終わる」は
dump() の呼び出し回数で判定する (--dump が guard 側に閉じ込められていた
過去の回帰を、main() 経由の 到達性で pin する)。
"""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))), "src"))

from layerctl import stat as stat_mod  # noqa: E402


class TestStatEntryPoint(unittest.TestCase):
    def test_dump_via_main_prints_one_frame(self):
        fake_t = object()
        with mock.patch.object(stat_mod.core, "detect",
                               return_value=fake_t) as det, \
             mock.patch.object(stat_mod, "dump") as dm:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = stat_mod.main(["--dump"])
        self.assertEqual(rc, 0)
        det.assert_called_once_with()
        dm.assert_called_once_with(fake_t)

    def test_no_transport_dump_returns_nonzero(self):
        with mock.patch.object(stat_mod.core, "detect", return_value=None), \
             redirect_stdout(io.StringIO()):
            rc = stat_mod.main(["--dump"])
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
