"""state_dir 解決と初回シードコピー (St0)。

対象 API (paths.py, 未実装 — 赤を承知で書く):

    paths.state_dir(flag=None, env=None, cwd=None, scope="") -> Path

解決優先順位:
  1. flag   (--state DIR)
  2. env    (LAYERCTL_HOME)
  3. cwd    (layers.tsv か layers.observed.tsv が置いてあるとき限り)
  4. XDG    ($XDG_DATA_HOME | ~/.local/share)/layerctl/<scope>/ を作る

副作用は mkdir と、will が無い場合の同梱 layers.tsv 初回コピーのみ。
2 度目以降は既存の will を書き換えない。
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


class StateDirBase(unittest.TestCase):
    """各テストに独立した tmp 三点セット (cwd / XDG / flag 先) を支給する。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="layerctl-st0-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cwd = self.mkdir("cwd")
        self.xdg = self.mkdir("xdg")
        self.env = {"LAYERCTL_HOME": "", "XDG_DATA_HOME": str(self.xdg)}

    def mkdir(self, name):
        p = self.tmp / name
        p.mkdir()
        return p


class TestStateDirResolution(StateDirBase):
    def test_1_env_home_wins_even_if_cwd_has_will(self):
        # cwd に意志があっても LAYERCTL_HOME の方が強い (3 より 2)
        (self.cwd / "layers.tsv").write_text("pkg\tA\n", encoding="utf-8")
        home = self.mkdir("home")
        self.env["LAYERCTL_HOME"] = str(home)
        from layerctl import paths
        d = paths.state_dir(env=self.env, cwd=self.cwd)
        self.assertEqual(d, home)
        self.assertTrue((home / "layers.tsv").exists())

    def test_2_state_flag_beats_env(self):
        home = self.mkdir("home")
        flag_dir = self.mkdir("by-flag")
        self.env["LAYERCTL_HOME"] = str(home)
        from layerctl import paths
        d = paths.state_dir(flag=str(flag_dir), env=self.env, cwd=self.cwd)
        self.assertEqual(d, flag_dir)
        # env 側には何も作らない
        self.assertFalse((home / "layers.tsv").exists())

    def test_3_cwd_with_will_is_used_as_is(self):
        # 意志が cwd にあればそこを使い、XDG 側には何も作らない (4 を起さない)
        (self.cwd / "layers.tsv").write_text("pkg\tC1\n", encoding="utf-8")
        from layerctl import paths
        d = paths.state_dir(env=self.env, cwd=self.cwd)
        self.assertEqual(d, self.cwd)
        self.assertFalse((self.xdg / "layerctl").exists())


class TestSeedCopy(StateDirBase):
    def test_4_fallback_creates_xdg_dir_and_seeds_bundle(self):
        # 何も無い空間では XDG 配下を作り、同梱 layers.tsv を初回コピーする
        from layerctl import paths
        d = paths.state_dir(scope="sc53f", env=self.env, cwd=self.cwd)
        expect = self.xdg / "layerctl" / "sc53f"
        self.assertEqual(d, expect)
        will = expect / "layers.tsv"
        self.assertTrue(will.exists())
        # 中身は同梱物の原本と同一 (UAD 由来の汎用初期値)。
        # bundled_will() 経由で比べる — St1 で layerctl/data/ へ移しても生存させる
        self.assertEqual(
            will.read_bytes(),
            paths.bundled_will().read_bytes(),
        )
        # observed は捏造しない (snapshot の産物)
        self.assertFalse((expect / "layers.observed.tsv").exists())

    def test_5_second_call_never_rewrites_existing_will(self):
        from layerctl import paths
        d1 = paths.state_dir(env=self.env, cwd=self.cwd)
        will = d1 / "layers.tsv"
        will.write_text("user.will.pkg\tA\n", encoding="utf-8")
        d2 = paths.state_dir(env=self.env, cwd=self.cwd)
        self.assertEqual(d1, d2)
        # ユーザーの意志は温存される
        self.assertEqual(will.read_text(encoding="utf-8"), "user.will.pkg\tA\n")

    def test_6_observed_only_cwd_gets_will_seeded(self):
        # 規則3は「will か observed のどちらか」。observed だけでも cwd を選び、
        # 意志が無いぶんは同梱物を seed する (plan が落ちる穴を塞ぐ)
        (self.cwd / "layers.observed.tsv").write_text("pkg\tC1\n", encoding="utf-8")
        from layerctl import paths
        d = paths.state_dir(env=self.env, cwd=self.cwd)
        self.assertEqual(d, self.cwd)
        self.assertTrue((self.cwd / "layers.tsv").exists())
        self.assertFalse((self.xdg / "layerctl").exists())


class TestFlagAndEnvHygiene(StateDirBase):
    """7/8: 空文字 env と ~ 展開。expanduser を偽 home へ曲げて純粋に保つ。"""

    @staticmethod
    def fake_expand(fakehome):
        return lambda p, fh=str(fakehome): p.replace("~", fh, 1)

    def test_7_empty_env_strings_are_treated_as_unset(self):
        # LAYERCTL_HOME="" / XDG_DATA_HOME="" で "...//layerctl" を作らない
        env = {"LAYERCTL_HOME": "", "XDG_DATA_HOME": ""}
        fakehome = self.mkdir("fh")
        from layerctl import paths
        with mock.patch("os.path.expanduser", self.fake_expand(fakehome)):
            d = paths.state_dir(env=env, cwd=self.cwd)
        expected = fakehome / ".local" / "share" / "layerctl"
        self.assertEqual(d, expected)
        self.assertNotIn("//", str(d))
        self.assertTrue(expected.is_dir())

    def test_8_state_flag_tilde_is_expanded(self):
        # --state '~/foo' は展開される。literal な '~' 目录は作らない
        fakehome = self.mkdir("fh")
        from layerctl import paths
        with mock.patch("os.path.expanduser", self.fake_expand(fakehome)):
            d = paths.state_dir(flag="~/foo", env={}, cwd=self.cwd)
        self.assertEqual(d, fakehome / "foo")
        self.assertTrue((fakehome / "foo").is_dir())
        self.assertFalse((self.cwd / "~").exists())
class TestOrigCwdInjection(StateDirBase):
    """テスト9: シム (layers) が cd 前に export する LAYERCTL_ORIG_CWD の注入。

    「インストール済み CLI を別ディレクトリから使う」経路の保障。
    シムはリポジトリへ cd してから python3 を起動するため、プロセス cwd は
    リポジトリになる。state_dir 解決はここで渡した cwd (= リポジトリ相当)
    ではなく orig (呼び出し元) を見なければならない。
    """

    def test_9_orig_cwd_governs_rule3_and_relative_state(self):
        orig = self.mkdir("caller")       # /tmp 相当: 呼び出し元の意志
        repo_like = self.mkdir("repo")    # シムの cd 先相当: 同梱/管理の意志
        (orig / "layers.tsv").write_text("pkg\tO\n", encoding="utf-8")
        (repo_like / "layers.tsv").write_text("pkg\tR\n", encoding="utf-8")
        self.env["LAYERCTL_ORIG_CWD"] = str(orig)
        from layerctl import paths

        # 規則3はプロセス cwd (cwd= 引数) ではなく orig を見る。
        # 落ちるなら repo の意志 R が使われている (= 当時の壊れ方)
        d = paths.state_dir(env=self.env, cwd=repo_like)
        self.assertEqual(d, orig)

        # 相対 --state も orig 基準。repo 基準で resolve されたら違反
        d2 = paths.state_dir(flag="./mystate", env=self.env, cwd=repo_like)
        self.assertEqual(d2, orig / "mystate")
        self.assertTrue((orig / "mystate" / "layers.tsv").exists())

    def test_10_relative_home_resolves_against_orig_cwd_too(self):
        # LAYERCTL_HOME 相対は St1 で _anchored() 共通経由になった。
        # assert を足して固定する (プロセス cwd に釣られる回帰のピン)。
        orig = self.mkdir("caller")
        repo_like = self.mkdir("repo")
        self.env["LAYERCTL_ORIG_CWD"] = str(orig)
        self.env["LAYERCTL_HOME"] = "./homestate"
        from layerctl import paths

        d = paths.state_dir(env=self.env, cwd=repo_like)
        self.assertEqual(d, orig / "homestate")
        self.assertTrue((orig / "homestate" / "layers.tsv").exists())
        self.assertFalse((repo_like / "homestate").exists())


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
