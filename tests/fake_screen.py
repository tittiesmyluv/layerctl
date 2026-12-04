"""_ui() の描画を記録する偽 curses スクリーン。

curses 本体の A_* / color_pair の戻り値は ncurses の構成で変わるため、
bit を自前で固定する。bit 割当:

    bold=1  dim=2  reverse=4  underline=8
    color_pair(n) = 16 << n   (n は 0..7、canon で "lp:N" に正規化)

8未満は属性4種、16以上は color_pair に分解する。color_pair(0) は lp:0。
tui.py が実際に触る curses 属性は実物から列挙して全て patch する
(grep -no 'curses\\.[A-Za-z_]*' の結果 + 将来触るかもしれない組を防御的に)。
"""
import curses
import unicodedata
from unittest import mock

_BOLD, _DIM, _REV, _UNDER = 1, 2, 4, 8
_PAIR_SHIFT = 5                      # 16 << n の bit_length は n+5
_NAMES = {_BOLD: "bold", _DIM: "dim", _REV: "reverse", _UNDER: "underline"}
_COLORS = {"MAGENTA": 1, "CYAN": 2, "YELLOW": 3,
           "GREEN": 4, "RED": 5, "WHITE": 7}


def canon(attr):
    """内部 bit 表現を人間可読の文字列へ正規化 (例: 'lp:3+bold')。"""
    a = int(attr) & 0xFFFF
    parts = []
    for bit, name in _NAMES.items():
        if a & bit:
            parts.append(name)
            a &= ~bit
    while a:
        low = a & -a
        n = low.bit_length() - _PAIR_SHIFT
        if n < 0:
            raise AssertionError("未知の属性 bit: %#x" % low)
        parts.append("lp:%d" % n)
        a ^= low
    return "+".join(sorted(parts))


def install_fake_curses():
    """tui.py が import している curses モジュール属性を差し替える。undo を返す。"""

    def color_pair(n):
        return 16 << n

    class CursesError(Exception):
        pass

    patches = {
        # _ui が毎フレーム叩く組
        "start_color": lambda: None,
        "use_default_colors": lambda: None,
        "curs_set": lambda n: None,
        "init_pair": lambda i, fg, bg: None,
        "color_pair": color_pair,
        "A_BOLD": _BOLD, "A_DIM": _DIM, "A_REVERSE": _REV, "A_UNDERLINE": _UNDER,
        "COLOR_MAGENTA": _COLORS["MAGENTA"], "COLOR_CYAN": _COLORS["CYAN"],
        "COLOR_YELLOW": _COLORS["YELLOW"], "COLOR_GREEN": _COLORS["GREEN"],
        "COLOR_RED": _COLORS["RED"], "COLOR_WHITE": _COLORS["WHITE"],
        # キーハンドラが参照する KEY_* (実数値。0 で足りる所以外は本物に合わせる)
        "KEY_UP": 259, "KEY_DOWN": 258, "KEY_LEFT": 260, "KEY_RIGHT": 261,
        # 現コード未使用だが、改修時に触れても環境依存で落ちないようにする
        "has_colors": lambda: True,
        "COLORS": 256,
        "napms": lambda ms: None,
        "error": CursesError,
        "wrapper": lambda fn, *a, **kw: None,
    }
    p = mock.patch.multiple(curses, create=True, **patches)
    p.start()
    return p.stop


def cols(s):
    """端末占有桁数。east_asian_width の W/F を2として数える (disp_width と同一規則)。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


class FakeScreen:
    """addstr 呼び出しを (y, x, text, canon_attr) で記録。refresh() がフレームを区切る。"""

    def __init__(self, h=30, w=100, keys=(ord("q"),)):
        self.h, self.w = h, w
        self.keys = list(keys)
        self.calls = []
        self.frames = []

    def getmaxyx(self):
        return self.h, self.w

    def erase(self):
        pass

    def addstr(self, y, x, text, attr=0):
        if not (0 <= y < self.h and 0 <= x < self.w):
            raise ValueError("座標範囲外: %r" % ((y, x),))
        if x + cols(text) > self.w:
            raise ValueError("桁あふれ: y=%d x=%d cols=%d text=%r" % (y, x, cols(text), text))
        self.calls.append((y, x, text, canon(attr)))

    def refresh(self):
        self.frames.append(list(self.calls))
        self.calls = []

    def getch(self):
        return self.keys.pop(0) if self.keys else ord("q")
