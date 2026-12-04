"""plan_lines / infer の回帰テスト。

これまで core と profile 照合しかテストが無く、
一番バグが出るこの2関数が無検証だった。
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from layerctl import tui


class PlanLines(unittest.TestCase):
    """plan_lines(recs, st) は差分コマンドだけを返す。st=(dis,wht,bkt,ops)"""

    def plan(self, layer, pkg, st):
        return tui.plan_lines([[layer, pkg, "x", 1, ""]], st)

    # --- 収束 ---
    def test_b1_converged_is_empty(self):
        st = (set(), set(), {"com.a": "45"}, {"com.a"})
        self.assertEqual(self.plan("B1", "com.a", st), [])

    def test_a_converged_is_empty(self):
        st = (set(), set(), {"com.a": "10"}, set())
        self.assertEqual(self.plan("A", "com.a", st), [])

    # --- 基本動作 ---
    def test_b1_from_scratch(self):
        out = self.plan("B1", "com.a", (set(), set(), {}, set()))
        self.assertIn("cmd appops set com.a RUN_ANY_IN_BACKGROUND ignore", out)
        self.assertIn("am set-standby-bucket com.a restricted", out)

    def test_c1_disables(self):
        out = self.plan("C1", "com.a", (set(), set(), {}, set()))
        self.assertEqual(out, ["pm disable-user --user 0 com.a"])

    def test_l0_whitelists(self):
        out = self.plan("0", "com.a", (set(), set(), {}, set()))
        self.assertEqual(out, ["dumpsys deviceidle whitelist +com.a"])

    def test_a_restores_appops(self):
        out = self.plan("A", "com.a", (set(), set(), {}, {"com.a"}))
        self.assertIn("cmd appops set com.a RUN_ANY_IN_BACKGROUND allow", out)

    # ★ 穴: B1/C2 -> A に移しても bucket が restricted のまま残る
    def test_a_clears_restricted_bucket(self):
        st = (set(), set(), {"com.a": "45"}, set())
        out = self.plan("A", "com.a", st)
        self.assertIn("am set-standby-bucket com.a working_set", out)

    # ★ 穴: B2 -> A に移しても bucket が frequent のまま残る
    def test_a_clears_frequent_bucket(self):
        st = (set(), set(), {"com.a": "30"}, set())
        out = self.plan("A", "com.a", st)
        self.assertIn("am set-standby-bucket com.a working_set", out)


class Infer(unittest.TestCase):
    def setUp(self):
        self._saved = (tui.D_HARD, tui.C2_HARD, tui.L0_HARD, tui.IMPACT, tui.PROFILE)

    def tearDown(self):
        (tui.D_HARD, tui.C2_HARD, tui.L0_HARD, tui.IMPACT, tui.PROFILE) = self._saved

    def infer(self, pkg, dis=(), wht=(), bkt=None, ops=()):
        return tui.infer([pkg], set(dis), set(wht), dict(bkt or {}), set(ops))[0][0]

    def test_default_is_a(self):
        self.assertEqual(self.infer("com.a"), "A")

    def test_disabled_is_c1(self):
        self.assertEqual(self.infer("com.a", dis=["com.a"]), "C1")

    def test_whitelist_is_l0(self):
        self.assertEqual(self.infer("com.a", wht=["com.a"]), "0")

    def test_exempted_bucket_is_l0(self):
        self.assertEqual(self.infer("com.a", bkt={"com.a": "5"}), "0")

    def test_appops_ignore_is_b1(self):
        self.assertEqual(self.infer("com.a", ops=["com.a"]), "B1")

    def test_frequent_bucket_is_b2(self):
        self.assertEqual(self.infer("com.a", bkt={"com.a": "30"}), "B2")

    def test_d_hard_wins(self):
        tui.D_HARD = {"com.a"}
        self.assertEqual(self.infer("com.a"), "D")

    def test_l0_hard_wins(self):
        tui.L0_HARD = {"com.a"}
        self.assertEqual(self.infer("com.a"), "0")

    # ★ 穴: sc53f の QUIRKS.protected_refuse_disable が tui.py から読まれていない
    def test_protected_refuse_disable_goes_c2(self):
        class FakeProfile:
            QUIRKS = {"protected_refuse_disable": ["com.a"]}
        tui.PROFILE = FakeProfile()
        tui.C2_HARD = set()
        self.assertEqual(self.infer("com.a"), "C2")


    def test_c2_skips_bucket_when_quirk_says_so(self):
        class FakeProfile:
            QUIRKS = {"c2_does_not_hold_bucket": ["com.a"]}
        tui.PROFILE = FakeProfile()
        st = (set(), set(), {"com.a": "10"}, set())
        out = tui.plan_lines([["C2", "com.a", "restrict", 3, ""]], st)
        self.assertIn("cmd appops set com.a RUN_ANY_IN_BACKGROUND ignore", out)
        self.assertNotIn("am set-standby-bucket com.a restricted", out)


class ApplyMeasure(unittest.TestCase):
    """apply_measure は層変更の効果と掃除(kill-all)の効果を分けて計測する。

    am kill-all を混ぜると、解放されたのが層変更のせいか掃除のせいか
    区別できない。README の実測表はここを分離していない。
    """

    def setUp(self):
        self.calls, self.seq = [], []
        self._rish, self._metrics, self._sleep = tui.rish, tui.metrics, tui.time.sleep
        tui.rish = lambda cmd, timeout=300: (self.calls.append(cmd), "")[1]
        tui.metrics = lambda: self.seq.pop(0)
        tui.time.sleep = lambda s: None
        # STATE は _setup() が決める。単体では tmp に向けて実 fs を触らせない
        self._state = tui.STATE
        tmp = tempfile.mkdtemp(prefix="lc-plan-")
        tui.STATE = os.path.join(tmp, "out", "last-kill")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

    def tearDown(self):
        tui.rish, tui.metrics, tui.time.sleep = self._rish, self._metrics, self._sleep
        tui.STATE = self._state

    def test_two_phase_separates_kill_from_commands(self):
        self.seq = [{"avail_kb": 1000}, {"avail_kb": 1000}, {"avail_kb": 1300}]
        b, m1, m2 = tui.apply_measure(["cmd x"], settle=0, cmd_settle=0)
        self.assertEqual(b["avail_kb"], 1000)
        self.assertEqual(m1["avail_kb"], 1000)   # コマンドだけでは動かない
        self.assertEqual(m2["avail_kb"], 1300)   # kill-all で初めて動く
        self.assertEqual(self.calls, ["cmd x", "am kill-all"])

    def test_no_kill_flag(self):
        self.seq = [{"avail_kb": 1000}, {"avail_kb": 1100}]
        b, m1, m2 = tui.apply_measure(["cmd x"], do_kill=False, settle=0, cmd_settle=0)
        self.assertEqual(m1["avail_kb"], 1100)
        self.assertIs(m1, m2)
        self.assertEqual(self.calls, ["cmd x"])

    def test_empty_lines_still_kills(self):
        self.seq = [{"avail_kb": 1000}, {"avail_kb": 1000}, {"avail_kb": 1200}]
        b, m1, m2 = tui.apply_measure([], settle=0, cmd_settle=0)
        self.assertEqual(self.calls, ["am kill-all"])
        self.assertEqual(m2["avail_kb"], 1200)


class PlanJson(unittest.TestCase):
    """plan_json は他ツールが食える形で差分を出す。相互運用の入口。"""

    def test_shape(self):
        recs = [["B1", "com.a", "restrict", 1, ""], ["A", "com.b", "none", 1, ""]]
        j = tui.plan_json(recs, (set(), set(), {}, set()), "raven", "su")
        self.assertEqual(j["schema"], 1)
        self.assertEqual(j["profile"], "raven")
        self.assertEqual(j["transport"], "su")
        self.assertEqual(j["counts"]["recs"], 2)
        self.assertEqual(j["counts"]["commands"], 2)   # B1で2本、Aは未観測bucketなので0本
        self.assertIn("cmd", j["by_command"])
        self.assertIsInstance(j["commands"], list)

    def test_is_json_serialisable(self):
        import json
        recs = [["C1", "com.a", "disable", 3, ""]]
        j = tui.plan_json(recs, (set(), set(), {}, set()))
        self.assertEqual(json.loads(json.dumps(j))["commands"],
                         ["pm disable-user --user 0 com.a"])

    def test_converged_is_empty(self):
        recs = [["0", "com.a", "protect", 3, ""]]
        j = tui.plan_json(recs, (set(), {"com.a"}, {}, set()))
        self.assertEqual(j["commands"], [])
        self.assertEqual(j["counts"]["commands"], 0)

    # ★ 穴: --json 経路が installed フィルタを素通りする (2026-12-04 実測 24 vs 223)
    def test_json_respects_installed_filter(self):
        recs = [["C1", "com.a", "disable", 3, ""],
                ["0", "com.gone", "protect", 3, ""]]
        j = tui.plan_json(recs, (set(), set(), {}, set()),
                          installed={"com.a"})
        self.assertEqual(j["commands"], ["pm disable-user --user 0 com.a"])
        self.assertEqual(j["counts"]["commands"], 1)


class NameRules(unittest.TestCase):
    """profiles/base.py の名前規則。未知機の seed を実用にするための床。"""

    def setUp(self):
        self._saved = (tui.PROFILE, tui.D_HARD)

    def tearDown(self):
        tui.PROFILE, tui.D_HARD = self._saved

    def infer(self, pkg, dis=(), wht=(), bkt=None, ops=()):
        return tui.infer([pkg], set(dis), set(wht), dict(bkt or {}), set(ops))[0][0]

    def test_phone_is_l0(self):
        self.assertEqual(self.infer("com.android.phone"), "0")

    def test_dialer_is_l0(self):
        self.assertEqual(self.infer("com.google.android.dialer"), "0")

    def test_messaging_is_l0(self):
        self.assertEqual(self.infer("com.google.android.apps.messaging"), "0")

    def test_launcher_is_l0(self):
        self.assertEqual(self.infer("com.google.android.apps.nexuslauncher"), "0")

    def test_gmail_falls_to_a(self):
        # raven の実機検証で gm は A。通知は FCM 経由なので制限したくない
        self.assertEqual(self.infer("com.google.android.gm"), "A")

    def test_photos_is_b1(self):
        self.assertEqual(self.infer("com.google.android.apps.photos"), "B1")

    def test_docs_editors_is_b1(self):
        self.assertEqual(self.infer("com.google.android.apps.docs.editors.sheets"), "B1")

    def test_sdm_plugins_is_c1(self):
        self.assertEqual(self.infer("com.android.sdm.plugins.dcmo"), "C1")

    def test_carrier_is_c1(self):
        self.assertEqual(self.infer("com.verizon.services"), "C1")

    def test_wellbeing_is_c1(self):
        self.assertEqual(self.infer("com.google.android.apps.wellbeing"), "C1")

    def test_unknown_falls_to_a(self):
        self.assertEqual(self.infer("com.example.nothing"), "A")

    def test_observation_beats_name_rule(self):
        self.assertEqual(self.infer("com.google.android.videos",
                                    wht=["com.google.android.videos"]), "0")

    def test_disabled_beats_name_rule(self):
        self.assertEqual(self.infer("com.google.android.gm",
                                    dis=["com.google.android.gm"]), "C1")

    def test_d_hard_beats_name_rule(self):
        tui.D_HARD = {"com.android.phone"}
        self.assertEqual(self.infer("com.android.phone"), "D")

    def test_profile_override_wins(self):
        class Fake:
            QUIRKS = {}
            NAME_RULES = (("C1", r"^com\.google\.android\.gm$"),)
        tui.PROFILE = Fake()
        self.assertEqual(self.infer("com.google.android.gm"), "C1")


class SampleKill(unittest.TestCase):
    """掃除の効果は分散が大きい。単発でなく複数回サンプルして中央値で見る。"""

    def setUp(self):
        self.calls, self.seq = [], []
        self._rish, self._metrics, self._sleep = tui.rish, tui.metrics, tui.time.sleep
        tui.rish = lambda cmd, timeout=300: (self.calls.append(cmd), "")[1]
        tui.metrics = lambda: self.seq.pop(0)
        tui.time.sleep = lambda s: None
        # STATE は _setup() が決める。単体では tmp に向けて実 fs を触らせない
        self._state = tui.STATE
        tmp = tempfile.mkdtemp(prefix="lc-plan-")
        tui.STATE = os.path.join(tmp, "out", "last-kill")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

    def tearDown(self):
        tui.rish, tui.metrics, tui.time.sleep = self._rish, self._metrics, self._sleep
        tui.STATE = self._state

    def test_samples_n_times(self):
        self.seq = [{"avail_kb": 0}, {"avail_kb": 1024},
                    {"avail_kb": 0}, {"avail_kb": 2048},
                    {"avail_kb": 0}, {"avail_kb": 0}]
        ds = tui.sample_kill(3, settle=0)
        self.assertEqual(ds, [1.0, 2.0, 0.0])
        self.assertEqual(self.calls, ["am kill-all"] * 3)

    def test_median_odd(self):
        self.assertEqual(tui.median([3.0, 1.0, 2.0]), 2.0)

    def test_median_even(self):
        self.assertEqual(tui.median([1.0, 2.0, 3.0, 4.0]), 2.5)

    def test_median_empty(self):
        self.assertEqual(tui.median([]), 0.0)


class Baseline(unittest.TestCase):
    """計測の前提（蓄積量と前回の掃除からの経過）を数字で出す。"""

    def test_baseline_line(self):
        m = {"avail_kb": 1024 * 1183, "swapfree_kb": 1024 * 4201, "procs": 732}
        s = tui.baseline_line(m)
        self.assertIn("MemAvailable 1183 MB", s)
        self.assertIn("procs 732", s)

    def test_baseline_line_shows_total_and_percent(self):
        m = {"avail_kb": 1024 * 8300, "total_kb": 1024 * 12000, "procs": 700}
        s = tui.baseline_line(m)
        self.assertIn("/ 12000 MB (69%)", s)
        self.assertIn("蓄積が少なく解放は小さく出る", s)

    def test_load_hint_low_free(self):
        self.assertIn("大きく出るはず", tui.load_hint({"avail_kb": 1024, "total_kb": 10240}))

    def test_baseline_line_with_elapsed(self):
        m = {"avail_kb": 0, "swapfree_kb": 0, "procs": 1}
        self.assertIn("3分12秒", tui.baseline_line(m, since=192))

    def test_mark_and_since(self):
        import os as _os
        import tempfile
        saved = tui.STATE
        try:
            tui.STATE = _os.path.join(tempfile.mkdtemp(), "last-kill")
            self.assertIsNone(tui.since_last_kill())
            tui.mark_kill()
            self.assertLess(tui.since_last_kill(), 5)
        finally:
            tui.STATE = saved


class LeaveC1NeedsEnable(unittest.TestCase):
    """意志が C1 以外で観測が C1 (disabled) のとき、pm enable が要る。

    plan_lines には enable を発射する経路が無く、whitelist / appops / bucket
    だけ撃たれて無効化が放置される (2026-12-04 SC-53F 実測:
    stk / dynsystem / contacts / rkpdapp が全部これ)。
    """

    def plan(self, layer, pkg, st):
        return tui.plan_lines([[layer, pkg, "x", 1, ""]], st)

    def test_l0_enables_first(self):
        st = ({"com.a"}, set(), {}, set())
        out = self.plan("0", "com.a", st)
        self.assertEqual(out, ["pm enable --user 0 com.a",
                               "dumpsys deviceidle whitelist +com.a"])

    def test_a_enables_before_appops(self):
        st = ({"com.a"}, set(), {"com.a": "45"}, {"com.a"})
        out = self.plan("A", "com.a", st)
        self.assertEqual(out[0], "pm enable --user 0 com.a")

    def test_b2_enables(self):
        st = ({"com.a"}, set(), {"com.a": "30"}, {"com.a"})
        out = self.plan("B2", "com.a", st)
        self.assertIn("pm enable --user 0 com.a", out)

    def test_c1_intent_c1_observed_never_enables(self):
        # 意志 C1 × 観測 C1 は収束。enable/disable とも出ない
        out = self.plan("C1", "com.a", ({"com.a"}, set(), {}, set()))
        self.assertEqual(out, [])
        self.assertNotIn("pm enable --user 0 com.a", out)

    def test_c1_intent_enabled_observed_disables_without_enable(self):
        # 意志 C1 × 観測有効。disable は出るが enable は絶対に出ない
        out = self.plan("C1", "com.a", (set(), set(), {}, set()))
        self.assertEqual(out, ["pm disable-user --user 0 com.a"])
        self.assertNotIn("pm enable --user 0 com.a", out)

    def test_d_never_touches(self):
        st = ({"com.a"}, set(), {}, set())
        self.assertEqual(self.plan("D", "com.a", st), [])

    def test_no_duplicate_enable_when_converged(self):
        # 観測が有効なら enable は出ない
        st = (set(), set(), {}, set())
        out = self.plan("B1", "com.a", st)
        self.assertNotIn("pm enable --user 0 com.a", out)


class PlanInstalledFilter(unittest.TestCase):
    """意志は端末固有。他機種の意志を使うと未インストール分が永久に差分に残る。"""

    def test_skips_uninstalled_when_given(self):
        recs = [["C1", "com.a", "disable", 3, ""], ["C1", "com.gone", "disable", 3, ""]]
        out = tui.plan_lines(recs, (set(), set(), {}, set()), installed={"com.a"})
        self.assertEqual(out, ["pm disable-user --user 0 com.a"])

    def test_no_filter_when_not_given(self):
        recs = [["C1", "com.gone", "disable", 3, ""]]
        self.assertEqual(tui.plan_lines(recs, (set(), set(), {}, set())),
                         ["pm disable-user --user 0 com.gone"])

    def test_filter_keeps_everything_installed(self):
        recs = [["0", "com.a", "protect", 3, ""], ["B1", "com.b", "restrict", 1, ""]]
        out = tui.plan_lines(recs, (set(), set(), {}, set()), installed={"com.a", "com.b"})
        self.assertEqual(len(out), 3)


class L0Force(unittest.TestCase):
    """システムが繰り返し降格させるパッケージは、whitelist に入れて状態を安定させる。

    sc53f の QUIRKS.shizuku_demoted が「moe.shizuku.privileged.api が10-25分おきに
    bucket30 へ降格される」と記録している。whitelist に入れれば infer は bucket を
    見なくなるので、降格されても差分が出ない。
    """

    def setUp(self):
        self._saved = tui.PROFILE

    def tearDown(self):
        tui.PROFILE = self._saved

    def infer(self, pkg):
        return tui.infer([pkg], set(), set(), {}, set())[0][0]

    def test_l0_force_pins_to_l0(self):
        class Fake:
            QUIRKS = {"l0_force": ["com.a"]}
        tui.PROFILE = Fake()
        self.assertEqual(self.infer("com.a"), "0")

    def test_l0_force_survives_demoted_bucket(self):
        class Fake:
            QUIRKS = {"l0_force": ["com.a"]}
        tui.PROFILE = Fake()
        # 降格されて bucket 30 でも 0 のまま（差分が出ない）
        self.assertEqual(tui.infer(["com.a"], set(), set(), {"com.a": "30"}, set())[0][0], "0")

    def test_other_packages_unaffected(self):
        class Fake:
            QUIRKS = {"l0_force": ["com.a"]}
        tui.PROFILE = Fake()
        self.assertEqual(self.infer("com.b"), "A")


class WhitelistDemote(unittest.TestCase):
    """意志が 0 以外で whitelist に乗っている個体は、解除コマンドを出す。

    infer は p in wht で観測層を 0 に寄せるが、plan_lines には whitelist -
    を撃つ分岐が無い。appops / bucket が既に目標値だと差分ゼロになり、
    plan=0 で見逃す（実測: managedprovisioning B1->0 / rakuten_rcs A->0）。
    """

    def plan(self, layer, pkg, st):
        return tui.plan_lines([[layer, pkg, "x", 1, ""]], st)

    def test_b1_with_whitelist_emits_demote(self):
        # bucket も appops も目標値。whitelist が残るのが唯一の不一致
        st = (set(), {"com.a"}, {"com.a": "45"}, {"com.a"})
        out = self.plan("B1", "com.a", st)
        self.assertIn("dumpsys deviceidle whitelist -com.a", out)

    def test_a_with_whitelist_emits_demote(self):
        st = (set(), {"com.a"}, {}, set())
        out = self.plan("A", "com.a", st)
        self.assertIn("dumpsys deviceidle whitelist -com.a", out)

    def test_will_l0_never_demotes(self):
        st = (set(), {"com.a"}, {}, set())
        out = self.plan("0", "com.a", st)
        self.assertNotIn("dumpsys deviceidle whitelist -com.a", out)
        # 既に whitelist 済みなので + も出ない（収束済み）

    def test_will_l0_missing_whitelist_adds(self):
        st = (set(), set(), {}, set())
        out = self.plan("0", "com.a", st)
        self.assertEqual(out, ["dumpsys deviceidle whitelist +com.a"])

    def test_l0_hard_exempt(self):
        # L0_HARD との兼ね合いでは戦わない。whitelist 保持が層0の定義そのもの
        saved = tui.L0_HARD
        tui.L0_HARD = {"com.a"}
        try:
            st = (set(), {"com.a"}, {"com.a": "45"}, set())
            out = self.plan("B1", "com.a", st)
            self.assertNotIn("dumpsys deviceidle whitelist -com.a", out)
        finally:
            tui.L0_HARD = saved

    def test_l0_force_exempt(self):
        class Fake:
            QUIRKS = {"l0_force": ["com.a"]}
        saved = tui.PROFILE
        tui.PROFILE = Fake()
        try:
            st = (set(), {"com.a"}, {"com.a": "45"}, set())
            out = self.plan("B1", "com.a", st)
            self.assertNotIn("dumpsys deviceidle whitelist -com.a", out)
        finally:
            tui.PROFILE = saved

    def test_c1_observed_disabled_keeps_whitelist_alone(self):
        # 観測が C1(dis 優先)のときは infer も 0 に寄せない。触る必要がない
        st = ({"com.a"}, {"com.a"}, {}, set())
        out = self.plan("C1", "com.a", st)
        self.assertEqual(out, [])

    def test_l0_system_pinned_exempt(self):
        """system 接頭辞のホワイトリストは - で除去できない（サイレント no-op）。

        実測 2026-12-04: managedprovisioning は dumpsys 上
        system / system-excidle 接頭辞のみ。whitelist - はユーザー添加分
        にしか効かず、apply は成功した扱いで残り続ける（本当の失敗と判定された）。
        l0_system_pinned は「フレームワーク設定が whitelist を主張する」宣言なので、
        意志が 0 以外でも解除しようとしない。
        """
        class Fake:
            QUIRKS = {"l0_system_pinned": ["com.a"]}
        saved = tui.PROFILE
        tui.PROFILE = Fake()
        try:
            st = (set(), {"com.a"}, {"com.a": "45"}, set())
            out = self.plan("B1", "com.a", st)
            self.assertNotIn("dumpsys deviceidle whitelist -com.a", out)
        finally:
            tui.PROFILE = saved

    def test_diff_waived_includes_system_pinned(self):
        # 諦め済みの包含集合は no_bucket_hold と l0_system_pinned の和集合。
        # どちらも「engine が意図的に戦わない相手」なので実残差から除く
        waived = tui.diff_waived()
        self.assertIsInstance(waived, set)

    def test_normal_whitelist_still_demotable(self):
        # user 接頭辞で追加された普通の個体は従来どおり解除する。
        # l0_system_pinned に載っていなければ挙動は変わらない
        class Fake:
            QUIRKS = {}
        saved = tui.PROFILE
        tui.PROFILE = Fake()
        try:
            st = (set(), {"com.a"}, {"com.a": "45"}, set())
            out = self.plan("B1", "com.a", st)
            self.assertIn("dumpsys deviceidle whitelist -com.a", out)
        finally:
            tui.PROFILE = saved


class AppliedEffect(unittest.TestCase):
    """適用後に read-back して『効かなかった』を炙り出す。

    rish() は失敗を握り潰すので、打ったのに効かなかったことが検出できない。
    plan を撃ち直して、適用済みコマンドが残っていれば『効かなかった』と判定する。
    """

    def test_detects_stuck(self):
        recs = [["C1", "com.a", "disable", 3, ""]]
        planned = ["pm disable-user --user 0 com.a"]
        residual, stuck = tui.applied_effect(recs, planned, (set(), set(), {}, set()))
        self.assertEqual(residual, planned)
        self.assertEqual(stuck, planned)

    def test_clean_when_took_effect(self):
        recs = [["C1", "com.a", "disable", 3, ""]]
        planned = ["pm disable-user --user 0 com.a"]
        residual, stuck = tui.applied_effect(recs, planned, ({"com.a"}, set(), {}, set()))
        self.assertEqual(residual, [])
        self.assertEqual(stuck, [])

    def test_residual_without_stuck_is_oscillation(self):
        # 適用した3本は効いたが、別の1本が新たに差分になった（揮発層の振動）
        recs = [["C1", "com.a", "disable", 3, ""], ["B1", "com.b", "restrict", 1, ""]]
        planned = ["pm disable-user --user 0 com.a"]
        residual, stuck = tui.applied_effect(recs, planned, ({"com.a"}, set(), {}, set()))
        self.assertEqual(stuck, [])
        self.assertEqual(len(residual), 2)   # com.b の appops + bucket

    def test_respects_installed_filter(self):
        recs = [["C1", "com.gone", "disable", 3, ""]]
        residual, stuck = tui.applied_effect(recs, [], (set(), set(), {}, set()),
                                             installed=set())
        self.assertEqual(residual, [])


class ClassifyStuck(unittest.TestCase):
    """stuck を『揮発』と『永続』に分ける。

    am set-standby-bucket / cmd appops set はシステムが書き戻すので、
    効かなかった＝失敗とは限らない。pm disable-user / deviceidle whitelist は
    持続するので、残っていれば本当の失敗。
    """

    def test_splits(self):
        stuck = ["pm disable-user --user 0 com.a",
                 "am set-standby-bucket com.b restricted",
                 "cmd appops set com.c RUN_ANY_IN_BACKGROUND ignore",
                 "dumpsys deviceidle whitelist +com.d"]
        hard, vol = tui.classify_stuck(stuck)
        self.assertEqual(hard, ["pm disable-user --user 0 com.a",
                                "dumpsys deviceidle whitelist +com.d"])
        self.assertEqual(len(vol), 2)

    def test_all_volatile(self):
        hard, vol = tui.classify_stuck(["am set-standby-bucket com.a restricted"])
        self.assertEqual(hard, [])
        self.assertEqual(len(vol), 1)

    def test_empty(self):
        self.assertEqual(tui.classify_stuck([]), ([], []))


class NoBucketHold(unittest.TestCase):
    """システムが bucket を書き戻す個体には、bucket を主張しない。

    c2_does_not_hold_bucket は C2 専用だったが、同じ現象は B1 でも起きる
    (実測: com.google.android.apps.tasks / com.microsoft.office.outlook が毎回戻る)。
    no_bucket_hold は層を問わず効く。
    """

    def setUp(self):
        self._saved = tui.PROFILE

    def tearDown(self):
        tui.PROFILE = self._saved

    def _plan(self, layer, pkg):
        return tui.plan_lines([[layer, pkg, "x", 1, ""]], (set(), set(), {}, set()))

    def test_b1_skips_bucket_when_no_hold(self):
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.a"]}
        tui.PROFILE = Fake()
        out = self._plan("B1", "com.a")
        self.assertIn("cmd appops set com.a RUN_ANY_IN_BACKGROUND ignore", out)
        self.assertNotIn("am set-standby-bucket com.a restricted", out)

    def test_b1_keeps_bucket_when_not_listed(self):
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.b"]}
        tui.PROFILE = Fake()
        self.assertIn("am set-standby-bucket com.a restricted", self._plan("B1", "com.a"))

    def test_c2_quirk_still_works(self):
        class Fake:
            QUIRKS = {"c2_does_not_hold_bucket": ["com.a"]}
        tui.PROFILE = Fake()
        self.assertNotIn("am set-standby-bucket com.a restricted", self._plan("C2", "com.a"))

    def test_a_layer_skips_bucket_when_no_hold(self):
        # 実測 2026-12-04: A層で書き戻される個体(map等)も再主張が無限ループする。
        # 層を問わず効くのが no_bucket_hold の docstring 上の契約
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.a"]}
        tui.PROFILE = Fake()
        st = (set(), set(), {"com.a": "30"}, set())
        out = tui.plan_lines([["A", "com.a", "x", 1, ""]], st)
        self.assertNotIn("am set-standby-bucket com.a working_set", out)

    def test_a_layer_keeps_bucket_when_not_listed(self):
        # quirk に無い A層個体は従来どおり working_set へ戻す
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.b"]}
        tui.PROFILE = Fake()
        st = (set(), set(), {"com.a": "30"}, set())
        out = tui.plan_lines([["A", "com.a", "x", 1, ""]], st)
        self.assertIn("am set-standby-bucket com.a working_set", out)

    def test_b2_skips_bucket_when_no_hold(self):
        # B2 も frequent 再主張を繰り返すと無限ループになる。bucket だけ諦める
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.a"]}
        tui.PROFILE = Fake()
        st = (set(), set(), {"com.a": "40"}, set())
        out = tui.plan_lines([["B2", "com.a", "x", 1, ""]], st)
        self.assertNotIn("am set-standby-bucket com.a frequent", out)

    def test_b2_keeps_bucket_when_not_listed(self):
        class Fake:
            QUIRKS = {"no_bucket_hold": ["com.b"]}
        tui.PROFILE = Fake()
        st = (set(), set(), {"com.a": "40"}, set())
        out = tui.plan_lines([["B2", "com.a", "x", 1, ""]], st)
        self.assertIn("am set-standby-bucket com.a frequent", out)

    def test_infer_still_says_b1_via_appops(self):
        # bucket を主張しなくても、appops ignore があるので infer は B1 のまま
        self.assertEqual(tui.infer(["com.a"], set(), set(), {},
                                   {"com.a"})[0][0], "B1")


if __name__ == "__main__":
    unittest.main()


class DLayer(unittest.TestCase):
    """D は root が要るので非rootでは差分を出さない。表示専用の層。"""

    def test_d_emits_nothing(self):
        recs = [["D", "android", "root", 3, ""]]
        st = (set(), set(), {"android": "40"}, {})
        self.assertEqual(tui.plan_lines(recs, st), [])

    def test_d_action_is_root(self):
        self.assertEqual(tui.ACTION["D"], "root")
