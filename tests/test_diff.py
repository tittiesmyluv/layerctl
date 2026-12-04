"""diff の内訳分類と表示フィルタのテスト。

diff は意志(will)と観測(now)の完全和集合を (pkg, 意志層, 観測層) の
三元組にする。分類は pkg の完全一致のみで行い、前方一致で寄せない。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from layerctl import tui


class DiffCounts(unittest.TestCase):
    """diff_counts(ch, waived) は (未インストール, 意志不在, 諦め済み, 実残差)

    諦め済みは no_bucket_hold 等、engine が意図的に戦わない相手の
    包含集合(waived)に載る個体。実残差からは除いて数える。
    """

    def test_mixed_classification(self):
        # b が "-" は未インストール。a が "-" は意志不在。それ以外は実残差
        ch = [("com.a", "C1", "-"),       # 未インストール
              ("com.b", "-", "A"),        # 意志不在
              ("com.c", "B1", "A")]       # 実残差
        self.assertEqual(tui.diff_counts(ch), (1, 1, 0, 1))

    def test_prefix_name_does_not_leak(self):
        # com.a と com.a.theme は別個体。完全一致でのみ分類する
        ch = [("com.a", "C1", "-"),
              ("com.a.theme.pixel", "-", "A")]
        self.assertEqual(tui.diff_counts(ch), (1, 1, 0, 0))

    def test_waived_split_out_of_resid(self):
        # 両列が存在し、waived に載る個体は諦め済みへ。実残差から除かれる
        ch = [("com.a", "C1", "-"),
              ("com.b", "-", "A"),
              ("com.map", "A", "B2"),   # no_bucket_hold 相当
              ("com.c", "B1", "A")]
        self.assertEqual(tui.diff_counts(ch, {"com.map"}), (1, 1, 1, 1))

    def test_waived_only_hits_both_sides_present(self):
        # 片列だけの行（未インストール / 意志不在）は waived に載っていても
        # 各自の分類を優先する
        ch = [("com.map", "A", "-"), ("com.x", "-", "A")]
        self.assertEqual(tui.diff_counts(ch, {"com.map", "com.x"}), (1, 1, 0, 0))

    def test_counts_stable_without_all_flag(self):
        # 集計は組み立てた ch そのものから1回数える。表示フィルタと独立で、
        # --all の有無で集計値が動かない
        ch = [("com.a", "C1", "-"),
              ("com.b", "-", "A"),
              ("com.c", "B1", "A")]
        self.assertEqual(tui.diff_counts(ch), (1, 1, 0, 1))
        shown_default = tui.diff_view(ch, show_all=False, residual_only=False)
        shown_all = tui.diff_view(ch, show_all=True, residual_only=False)
        shown_residual = tui.diff_view(ch, show_all=False, residual_only=True)
        # 表示行数は --all / --residual で変わるが、集計値は ch から不変
        self.assertEqual(len(shown_default), 2)
        self.assertEqual(len(shown_all), 3)
        self.assertEqual(len(shown_residual), 1)
        self.assertEqual(tui.diff_counts(ch), (1, 1, 0, 1))
        # --residual は実残差の行だけを出す
        self.assertEqual(shown_residual, [("com.c", "B1", "A")])

    def test_view_hides_uninstalled_by_default(self):
        ch = [("com.a", "C1", "-"), ("com.b", "B1", "A")]
        shown = tui.diff_view(ch, show_all=False, residual_only=False)
        self.assertEqual(shown, [("com.b", "B1", "A")])
        shown_all = tui.diff_view(ch, show_all=True, residual_only=False)
        self.assertEqual(shown_all, ch)

    def test_residual_excludes_waived_but_display_keeps_them(self):
        ch = [("com.map", "A", "B2"), ("com.c", "B1", "A")]
        view = tui.diff_view(ch, show_all=False, residual_only=True,
                             waived={"com.map"})
        self.assertEqual(view, [("com.c", "B1", "A")])
        # 通常表示・--all では諦め済みの行もそのまま出す
        self.assertEqual(tui.diff_view(ch, show_all=False, residual_only=False,
                                       waived={"com.map"}), ch)
        self.assertEqual(tui.diff_view(ch, show_all=True, residual_only=False,
                                       waived={"com.map"}), ch)


if __name__ == "__main__":
    unittest.main()

