"""行組み立て純関数 (disp_width / truncate / list_row / footer_rows / header_rows) の単体テスト。

step2 で tui.py から切り出した関数の契約を固定する。描画全体の invariant は
test_ui_render.py (golden) の担当。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from layerctl.tui import disp_width, truncate, list_row, footer_rows, header_rows


class DispWidth(unittest.TestCase):
    def test_ascii(self):
        self.assertEqual(disp_width("abc"), 3)

    def test_mixed_cjk(self):
        self.assertEqual(disp_width("あa"), 3)

    def test_fullwidth_kana_and_hankaku(self):
        self.assertEqual(disp_width("ｱ"), 1)      # halfwidth katakana
        self.assertEqual(disp_width("ｱｲｳ"), 3)

    def test_empty(self):
        self.assertEqual(disp_width(""), 0)


class Truncate(unittest.TestCase):
    def test_no_overflow_untouched(self):
        self.assertEqual(truncate("abc", 10), "abc")

    def test_ascii_cut_appends_ellipsis(self):
        out = truncate("abcdef", 4)
        self.assertEqual(out, "abc…")
        self.assertLessEqual(disp_width(out), 4)

    def test_cjk_counts_double(self):
        self.assertEqual(truncate("あいうえお", 5), "あい…")

    def test_exact_fit_untouched(self):
        self.assertEqual(truncate("abcd", 4), "abcd")

    def test_width_one_is_ellipsis_only(self):
        self.assertEqual(truncate("abc", 1), "…")
        self.assertEqual(truncate("あいう", 1), "…")

    def test_result_always_fits(self):
        for width in (1, 2, 3, 5, 9):
            out = truncate("亜ia枠b", width)
            self.assertLessEqual(disp_width(out), width)


class ListRow(unittest.TestCase):
    def test_plain(self):
        text, attrs = list_row("!", "com.example.app", 40, False, False, pair=2)
        self.assertEqual(text, "!   com.example.app")
        self.assertEqual(attrs, "lp:2")

    def test_changed_underline(self):
        _, attrs = list_row("!", "p", 40, True, False, pair=1)
        self.assertIn("underline", attrs)
        self.assertIn("lp:1", attrs)

    def test_selected_reverse(self):
        _, attrs = list_row("!", "p", 40, False, True, pair=3)
        self.assertIn("reverse", attrs)

    def test_both_compose(self):
        _, attrs = list_row("!!", "p", 40, True, True, pair=4, dim=True)
        self.assertEqual(sorted(attrs.split("+")),
                         ["dim", "lp:4", "reverse", "underline"])

    def test_pkg_truncated_to_width(self):
        text, _ = list_row("!", "com.a.very.long.package.name.beyond.width", 20, False, False)
        # 先頭3桁(mark)+1空白を除いた本体が width (=20) 以内に収まる
        body = text[4:]
        self.assertLessEqual(disp_width(body), 20)


class FooterRows(unittest.TestCase):
    REC = ("0", "com.android.vending", "protect", 2, "配信の常駐")

    def test_three_rows(self):
        rows = footer_rows(self.REC, 3, "ok", 100, 30, mark="!!")
        self.assertEqual([r[0] for r in rows], [27, 28, 29])   # h-3, h-2, h-1
        self.assertEqual([r[1] for r in rows], [1, 1, 1])

    def test_attrs(self):
        rows = footer_rows(self.REC, 3, "ok", 100, 30)
        self.assertEqual(rows[0][3], "bold")
        self.assertEqual(rows[1][3], "")
        self.assertEqual(rows[2][3], "dim")

    def test_impact_text_and_latent_mark_leak(self):
        # sel_rec の risk=2 だが mark は呼び出し側の残留値をそのまま表示する (step3 で修正予定)
        rows = footer_rows(self.REC, 3, "ok", 100, 30, mark="!!!")
        self.assertEqual(rows[0][2], "IMPACT: 配信の常駐")
        self.assertEqual(rows[1][2],
                         "pkg=com.android.vending layer=0 action=protect risk=!!!")

    def test_each_row_within_width(self):
        long_status = "staged com.some.pkg -> B1   (space=cycle  a=apply)"
        rows = footer_rows(self.REC, 7, long_status, 40, 30)
        for y, x, text, attrs in rows:
            self.assertLessEqual(disp_width(text), 40)

    def test_missing_impact_becomes_dash(self):
        rows = footer_rows(("0", "p", "protect", 1, ""), 0, "s", 100, 30)
        self.assertEqual(rows[0][2], "IMPACT: -")


class HeaderRows(unittest.TestCase):
    RECS = [["0", "com.android.vending", "protect", 1, "配信の常駐"],
            ["0", "com.google.android.gms", "protect", 2, "push / 同期"],
            ["A", "jp.naver.line.android", "none", 1, "常駐メディア"],
            ["D", "com.android.settings", "root", 1, "システム"]]

    def test_left_pane_rows(self):
        rows = header_rows(self.RECS, cur_l=0, focus=0, staged_n=3)
        self.assertEqual(tuple(rows[0][:3]), (0, 1, "LAYERS"))
        self.assertEqual(rows[0][3], "bold")
        self.assertEqual(tuple(rows[1][:3]), (2, 1, "0   UNTOUCHABLE     2"))
        self.assertEqual(rows[1][3], "lp:1+reverse")     # focus=0 → 選択行は reverse
        self.assertEqual(rows[2][3], "lp:2")             # 非選択
        self.assertEqual(rows[7][3], "dim+lp:7")         # D 層 (rows[7]) は常に dim
        # staged 行は層行7本の直後 (rows[8])
        self.assertEqual(tuple(rows[8][:3]), (3 + 7, 1, "staged: 3"))

    def test_focus_one_gives_bold_selection(self):
        rows = header_rows(self.RECS, cur_l=1, focus=1)
        self.assertEqual(rows[2][3], "bold+lp:2")        # focus=1 → 選択行は bold
        self.assertEqual(rows[1][3], "lp:1")             # 非選択行は素の lp

    def test_right_panel_header_follows_cur_layer(self):
        rows = header_rows(self.RECS, cur_l=2)
        hdr = rows[-2]
        self.assertEqual(tuple(hdr[:3]), (0, 34, "B1  THROTTLED  (0)"))
        self.assertEqual(hdr[3], "bold")
        self.assertEqual(rows[-1][3], "dim")

    def test_staged_zero(self):
        rows = header_rows([], cur_l=0, staged_n=0)
        self.assertEqual(rows[8][2], "staged: 0")
        self.assertEqual(rows[-2][2], "0  UNTOUCHABLE  (0)")


if __name__ == "__main__":
    unittest.main()
