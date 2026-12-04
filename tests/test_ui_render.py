"""_ui() 第1フレームのゴールデンテスト。

curses 非依存の偽スクリーンで _ui を1回転させ、addstr 呼び出し列を
tests/fixtures/ui_baseline.json に固定する。以降の出力はこれと完全一致。

generate:  GOLDEN_REGEN=1 python3 -m unittest discover -s tests \\
               -p test_ui_render.py -v
verify:    python3 -m unittest discover -s tests -p test_ui_render.py -v
"""
import json
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from layerctl import tui
from fake_screen import FakeScreen, install_fake_curses

REPO = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "ui_baseline.json"
H, W = 30, 100

# recs 行 = [layer, pkg, action, risk, impact]。初期視点 cur_l=0 → "0" 層パネル。
# カバー: staged 2件 / risk 3 / CJK impact / D 層(dim) / 幅ギリギリの pkg 名
RECS = [
    ["0",  "com.android.vending",       "protect",   1, "配信の常駐"],
    ["0",  "com.google.android.gms",    "protect",   2, "push / 同期"],
    ["A",  "jp.naver.line.android",     "none",      1, "常駐メディア"],
    ["B1", "com.twitter.android",       "restrict",  2, "定期取得"],
    ["B2", "jp.mixi.minimo",            "frequent",  1, "通知保持"],
    ["C1", "com.spotify.music",         "disable",   3, "静止"],
    ["C2", "com.samsung.android.kgclient", "restrict", 1, "デバイスケア常駐"],
    ["D",  "com.android.settings",      "root",      1, "システム"],
]
# pkg -> orig 層。staged は 3件 (vending/twitter/spotify)。
# うち下線が付くのは "0" パネルに見えている vending の1行のみ
ORIG = {"com.android.vending": "C1", "com.google.android.gms": "0",
        "jp.naver.line.android": "A", "com.twitter.android": "C1",
        "jp.mixi.minimo": "B2", "com.spotify.music": "C2",
        "com.samsung.android.kgclient": "C2", "com.android.settings": "D"}


def _norm(frame):
    """絶対パスを <REPO> に潰してから返す (fixture の可搬性担保)。"""
    rep = str(REPO)
    return [list(e) for e in
            ((y, x, text.replace(rep, "<REPO>"), attr) for y, x, text, attr in frame)]


def first_frame():
    """tui._ui を本物の端末なしで1回転させ、第1フレームの addstr 列を返す。"""
    undo = install_fake_curses()
    try:
        fs = FakeScreen(h=H, w=W, keys=[ord("q")])   # 1回目の getch で即脱出
        # q は save(recs) する。save は TSV に触るのでモック (sig: save(recs, path=None))
        with mock.patch.object(tui, "save", lambda recs, path=None: None):
            tui._ui(fs, [list(r) for r in RECS], dict(ORIG))
        assert fs.frames, "_ui が1フレームも描画しなかった"
        return _norm(fs.frames[0])
    finally:
        undo()


class Golden(unittest.TestCase):
    def test_first_frame_matches_golden(self):
        got = first_frame()
        if os.environ.get("GOLDEN_REGEN"):
            FIXTURE.parent.mkdir(parents=True, exist_ok=True)
            FIXTURE.write_text(
                json.dumps(got, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8")
        want = json.loads(FIXTURE.read_text(encoding="utf-8"))
        for i, (a, b) in enumerate(zip(want, got)):
            if a != b:
                self.fail("%d行目で不一致\n  want: %r\n  got : %r" % (i, a, b))
        self.assertEqual(len(want), len(got),
                         "行数不一致 want=%d got=%d (差 %d行)" %
                         (len(want), len(got), abs(len(got) - len(want))))

    def test_deterministic(self):
        self.assertEqual(first_frame(), first_frame())


if __name__ == "__main__":
    unittest.main()
