#!/usr/bin/env python3
"""venice/layers - A/B/C/D layer switchboard (non-root, rish backend)"""
import argparse
import collections
import contextlib
import curses
import json
import os
import re
import sys
import time
import unicodedata

HOME = os.path.expanduser("~")
RISH = os.path.join(HOME, "rish")

# 所在は main() 内で paths.state_dir() を1回通して決める。
# シム (layers) は cd 前に LAYERCTL_ORIG_CWD を export し、paths.py は
# それを cwd 規則と相対パス解決の基準に使う (直接実行時は未設定)。
TSV = None    # layers.tsv          (意志 — seed だけが書く)
OBS = None    # layers.observed.tsv (観測 — snapshot だけが書く)
SDIR = None   # 解決済み state dir (--profile と plan --json が参照)
PLAN_TXT = None
STATE = None  # last-kill の時刻記録

LAYERS = ["0", "A", "B1", "B2", "C1", "C2", "D"]
TITLE = {"0": "UNTOUCHABLE", "A": "DAILY", "B1": "THROTTLED", "B2": "FREQUENT",
         "C1": "DEAD", "C2": "PINNED", "D": "GREYOUT"}
DESC = {"0": "instant / doze-protected", "A": "resident allowed",
        "B1": "background cut / notif delayed", "B2": "notif kept",
        "C1": "disabled", "C2": "protected pkg / throttled",
        "D": "root required / no diff"}
ACTION = {"0": "protect", "A": "none", "B1": "restrict", "B2": "frequent",
          "C1": "disable", "C2": "restrict", "D": "root"}

# 端末固有データは profiles/ に分離。下の load_profile() で注入される

_T = None

def rish(cmd, timeout=300):
    if _T is None:
        return ""
    try:
        return _T.run(cmd, timeout=timeout)
    except Exception:  # noqa: BLE001
        return ""

from . import core

from . import importers
from .profiles import base as pbase
from .profiles import load_profile
from . import paths

# import 時には端末に触れない: profile は常に generic で初期化しておき、
# 実機の当たり付け (getprop) は _setup() でのみ差し替える。--help は通らない
PROFILE = load_profile("", "")
D_HARD = PROFILE.D_HARD
C2_HARD = PROFILE.C2_HARD
L0_HARD = PROFILE.L0_HARD
IMPACT = PROFILE.IMPACT


def _setup(state_flag=None):
    """起動処理: transport 探知 → profile 決定 → state_dir 解決の順。"""
    global _T, PROFILE, D_HARD, C2_HARD, L0_HARD, IMPACT
    global TSV, OBS, SDIR, PLAN_TXT, STATE
    _T = core.detect(os.environ.get("VENICE_TRANSPORT"))
    PROFILE = load_profile(rish("getprop ro.product.model").strip(),
                           rish("getprop ro.board.platform").strip())
    D_HARD = PROFILE.D_HARD
    C2_HARD = PROFILE.C2_HARD
    L0_HARD = PROFILE.L0_HARD
    IMPACT = PROFILE.IMPACT
    scope = PROFILE.__name__.rsplit(".", 1)[-1]
    SDIR = str(paths.state_dir(flag=state_flag, env=os.environ,
                               cwd=os.getcwd(), scope=scope))
    TSV = os.path.join(SDIR, "layers.tsv")
    OBS = os.path.join(SDIR, "layers.observed.tsv")
    PLAN_TXT = os.path.join(SDIR, "plan.txt")
    STATE = os.path.join(SDIR, "out", "last-kill")
    return SDIR

# bucket 値: 10=ACTIVE 20=WORKING_SET 30=FREQUENT 40=RARE 45=RESTRICTED 50=NEVER
BUCKET_RESTRICTIVE = ("30", "40", "45", "50")
BUCKET_NEUTRAL = "working_set"


def _quirks_list(key):
    """QUIRKS を呼び出し時に読む（プロファイル差し替えに追随させるため）"""
    return set(PROFILE.QUIRKS.get(key, ()))


# 外部リストの verdict を層に写像する。語彙は importers が正規化済み。
VERDICT_LAYER = {
    "recommended": "C1",   # 消してよい
    "advanced": "C1",
    "expert": "B1",        # 止めると影響が出る
    "unsafe": "A",         # 触らない
    "keep": "A",
    "": "C1",              # verdict 無しの debloat リスト
}


def import_recs(path, as_layer=None):
    """外部リストを読み、層に写像して recs を返す。

    as_layer を渡すと全件その層に固定する。渡さない場合も、端末の中核
    （D_HARD / C2_HARD / L0_HARD と QUIRKS）は verdict より優先する。
    """
    recs = []
    c2_hard = C2_HARD | _quirks_list("protected_refuse_disable")
    l0_hard = L0_HARD | _quirks_list("l0_force")
    for pkg, verdict in sorted(importers.load(path).items()):
        if as_layer:
            L = as_layer
        elif pkg in D_HARD:
            L = "D"
        elif pkg in c2_hard:
            L = "C2"
        elif pkg in l0_hard:
            L = "0"
        else:
            # 名前規則は外部リストの verdict より優先する（生命線を守る）
            L = name_layer(pkg) or VERDICT_LAYER.get(verdict or "", "C1")
        recs.append([L, pkg, ACTION[L], risk_of(L, pkg), IMPACT.get(pkg, "")])
    return recs


def merge_recs(old, new):
    """pkg を鍵にして上書き統合。並びは pkg 順。"""
    m = {r[1]: r for r in old}
    for r in new:
        m[r[1]] = r
    return [m[p] for p in sorted(m)]


def name_layer(p):
    """名前だけで層を推定する。観測が何も言わないときの最後の床。

    プロファイルの NAME_RULES が base より優先される。
    """
    for L, rx in tuple(getattr(PROFILE, "NAME_RULES", ())) + pbase.NAME_RULES:
        if re.search(rx, p):
            return L
    return None


def risk_of(L, p):
    if L in ("D", "0", "C2"):
        return 3
    if L == "C1" and p in IMPACT:
        return 2
    return 1

def probe():
    raw = rish("pm list packages")
    pkgs = sorted({l.strip()[8:] for l in raw.splitlines() if l.startswith("package:")})

    dis = set()
    for l in rish("pm list packages -d").splitlines():
        t = l.strip()
        if t.startswith("package:"):
            dis.add(t[8:])

    wht = set()
    for l in rish("dumpsys deviceidle whitelist").splitlines():
        f = l.strip().split(",")
        if len(f) >= 2 and f[1]:
            wht.add(f[1])

    # 能力検出: 一括取得が使えなければ個別に落ちる
    ops = set()
    if PROFILE.QUIRKS.get("appops_query_op", True):
        for l in rish("cmd appops query-op RUN_ANY_IN_BACKGROUND ignore").splitlines():
            t = l.strip()
            if t:
                ops.add(t.split()[0])
    else:
        for pk in pkgs:
            if "ignore" in rish("cmd appops get %s RUN_ANY_IN_BACKGROUND" % pk):
                ops.add(pk)

    bkt, rsn = {}, {}
    if PROFILE.QUIRKS.get("usagestats_bucket_dump", True):
        for l in rish("dumpsys usagestats").splitlines():
            t = l.strip()
            if not t.startswith("package="):
                continue
            f = t.split()
            try:
                pk = f[0][8:]; b = f[2].split("=")[1]; r = f[3].split("=")[1]
            except Exception:  # noqa: BLE001
                continue
            bkt[pk] = b; rsn[pk] = r
    else:
        for pk in pkgs:
            b = rish("am get-standby-bucket " + pk).strip()
            if b:
                bkt[pk] = b

    return pkgs, dis, wht, bkt, ops, rsn

def infer(pkgs, dis, wht, bkt, ops, rsn=None):
    # bucket: 5=EXEMPTED 10=ACTIVE 20=WORKING_SET 30=FREQUENT 40=RARE 45=RESTRICTED 50=NEVER
    B1_B, B2_B = ("45", "40", "50"), ("30",)
    # pm disable-user を拒む個体は C2 へ回す（profiles/*.py の QUIRKS に実測記録済み）
    c2_hard = C2_HARD | _quirks_list("protected_refuse_disable")
    recs = []
    for p in pkgs:
        b = bkt.get(p, "")
        if p in D_HARD:
            L = "D"
        elif p in c2_hard:
            L = "C2"
        elif p in L0_HARD or p in _quirks_list("l0_force"):
            L = "0"
        elif p in dis:
            L = "C1"
        elif b == "5" or p in wht:
            L = "0"
        elif b in B1_B or p in ops:
            L = "B1"
        elif b in B2_B:
            L = "B2"
        else:
            L = name_layer(p) or "A"
        recs.append([L, p, ACTION[L], risk_of(L, p), IMPACT.get(p, "")])
    return recs

def current_state():
    _, dis, wht, bkt, ops, _ = probe()
    return dis, wht, bkt, ops


def plan_lines(recs, st, installed=None):
    """recs と現在状態 st=(dis,wht,bkt,ops) の差分コマンドだけを返す。

    installed を渡すと、未インストールのパッケージを落とす。
    意志は端末固有なので、他機種の意志を使うと未インストール分が永久に差分に残る。
    """
    dis, wht, bkt, ops = st
    out = []
    for L, p, _a, _r, _imp in recs:
        if installed is not None and p not in installed:
            continue
        if L == "D":
            continue
        # 意志が C1 以外で観測が無効のときは、他のコマンドの前に有効化する。
        # enable なしで whitelist / bucket を撃っても無効のまま残る
        if L != "C1" and p in dis:
            out.append("pm enable --user 0 " + p)
        # infer は p in wht で観測層を 0 に寄せる。意志が 0 以外なのに whitelist に
        # 残っていると、appops / bucket が目標値のとき差分ゼロになり plan=0 で
        # 見逃す（実測: managedprovisioning B1->0 / rakuten_rcs A->0）。解除は
        # 持続するのでここで出す。L0 系（L0_HARD / l0_force）とは戦わない。
        # 観測が C1(dis 優先)のときは infer も 0 に寄せないので触らない
        if L != "0" and p in wht and p not in dis and \
           p not in L0_HARD and p not in _quirks_list("l0_force") and \
           p not in _quirks_list("l0_system_pinned"):
            out.append("dumpsys deviceidle whitelist -" + p)
        if L == "C1":
            if p not in dis:
                out.append("pm disable-user --user 0 " + p)
        elif L == "0":
            if p not in wht:
                out.append("dumpsys deviceidle whitelist +" + p)
        elif L in ("B1", "C2"):
            if p not in ops:
                out.append("cmd appops set %s RUN_ANY_IN_BACKGROUND ignore" % p)
            # 書き戻される個体は bucket を主張しない（実測）。
            # c2_does_not_hold_bucket は後方互換。no_bucket_hold は層を問わず効く
            if p in _quirks_list("no_bucket_hold") or \
               (L == "C2" and p in _quirks_list("c2_does_not_hold_bucket")):
                pass
            elif bkt.get(p) != "45":
                out.append("am set-standby-bucket %s restricted" % p)
        elif L == "B2":
            if p in ops:
                out.append("cmd appops set %s RUN_ANY_IN_BACKGROUND allow" % p)
            # 書き戻される個体は bucket を主張しない。no_bucket_hold は層を問わず効く
            if p in _quirks_list("no_bucket_hold"):
                pass
            elif bkt.get(p) != "30":
                out.append("am set-standby-bucket %s frequent" % p)
        elif L == "A":
            if p in ops:
                out.append("cmd appops set %s RUN_ANY_IN_BACKGROUND allow" % p)
            # 書き戻される個体は bucket を主張しない。no_bucket_hold は層を問わず効く
            if p in _quirks_list("no_bucket_hold"):
                pass
            # 制限系 bucket から中立へ戻す。未観測(None)は触らない
            elif bkt.get(p) in BUCKET_RESTRICTIVE:
                out.append("am set-standby-bucket %s %s" % (p, BUCKET_NEUTRAL))
    return out


def plan_json(recs, st, profile="", transport="", installed=None, state_dir=""):
    """差分を JSON で返す。他ツールから食える形にするための入口。"""
    lines = plan_lines(recs, st, installed)
    c = collections.Counter(x.split()[0] for x in lines)
    return {
        "schema": 1,
        "profile": profile,
        "transport": transport,
        "state_dir": state_dir,
        "counts": {"recs": len(recs), "commands": len(lines)},
        "by_command": dict(c.most_common()),
        "commands": lines,
    }


def metrics():
    o = rish("grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree' /proc/meminfo; "
             "echo procs $(ps -A | wc -l); cat /proc/loadavg")
    d = {"procs": 0, "load": 0.0}
    for l in o.splitlines():
        t = l.strip()
        if t.startswith("MemTotal"):
            d["total_kb"] = int(t.split()[1])
        elif t.startswith("MemAvailable"):
            d["avail_kb"] = int(t.split()[1])
        elif t.startswith("SwapTotal"):
            d["swaptotal_kb"] = int(t.split()[1])
        elif t.startswith("SwapFree"):
            d["swapfree_kb"] = int(t.split()[1])
        elif t.startswith("procs"):
            d["procs"] = int(t.split()[1])
        else:
            f = t.split()
            if f:
                with contextlib.suppress(ValueError):
                    d["load"] = float(f[0])
    return d


def show_delta(b, a):
    print("  MemAvailable  %+8.1f MB"
          % ((a.get("avail_kb", 0) - b.get("avail_kb", 0)) / 1024.0))
    print("  SwapFree      %+8.1f MB"
          % ((a.get("swapfree_kb", 0) - b.get("swapfree_kb", 0)) / 1024.0))
    print("  procs         %+8d" % (a.get("procs", 0) - b.get("procs", 0)))
    print("  load1         %+8.2f" % (a.get("load", 0.0) - b.get("load", 0.0)))


def mark_kill():
    """掃除した時刻を記録する。次回の『蓄積量』の説明に使う。"""
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        f.write(str(int(time.time())))


def since_last_kill():
    """前回の掃除からの経過秒。記録が無ければ None。"""
    try:
        with open(STATE) as f:
            return max(0.0, time.time() - int(f.read().strip()))
    except (OSError, ValueError):
        return None


def load_hint(m):
    """蓄積の見立て。空きが多ければ解放は小さく出る（閾値は経験則）。"""
    tot = m.get("total_kb", 0) or 1
    free = m.get("avail_kb", 0) / float(tot)
    if free >= 0.65:
        return "空きが多い。蓄積が少なく解放は小さく出る"
    if free >= 0.40:
        return "空きは中程度"
    return "空きが少ない。解放は大きく出るはず"


def baseline_line(m, since=None):
    """計測の前提。差分だけでは『なぜその数字か』が読めない。"""
    av, tot = m.get("avail_kb", 0), m.get("total_kb", 0)
    pct = (100.0 * av / tot) if tot else 0.0
    out = "MemAvailable %d MB / %d MB (%.0f%%) / SwapFree %d MB / procs %d" % (
        av // 1024, tot // 1024, pct, m.get("swapfree_kb", 0) // 1024, m.get("procs", 0))
    if since is not None:
        out += "   (前回の掃除から %d分%02d秒)" % (since // 60, since % 60)
    else:
        out += "   (前回の掃除の記録なし)"
    out += "\n  " + load_hint(m)
    return out


def sample_kill(n=5, settle=8.0):
    """am kill-all を n 回撃ち、各回の MemAvailable 差分(MB)を返す。

    掃除の効果は分散が大きい（実測 +1211 / +335 / -268 MB）。単発では語れない。
    """
    ds = []
    for _ in range(n):
        b = metrics()
        rish("am kill-all")
        mark_kill()
        time.sleep(settle)
        a = metrics()
        ds.append((a.get("avail_kb", 0) - b.get("avail_kb", 0)) / 1024.0)
    return ds


def median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2.0


def applied_effect(recs, planned, st_after, installed=None):
    """適用後に read-back して『効かなかった』を炙り出す。

    rish() は失敗を握り潰す。だから打ちっぱなしでは何が効かなかったか分からない。
    適用後にもう一度 plan を引き、適用済みコマンドが残っていれば stuck と判定する。

    戻り値: (residual, stuck)
    """
    residual = plan_lines(recs, st_after, installed)
    rset = set(residual)
    stuck = [c for c in planned if c in rset]
    return residual, stuck


# システムが書き戻すコマンド。効かなかった＝失敗とは限らない
VOLATILE_CMD = ("am set-standby-bucket", "cmd appops set")


def classify_stuck(stuck):
    """stuck を (永続で効かなかった, 揮発で書き戻された) に分ける。"""
    hard = [c for c in stuck if not c.startswith(VOLATILE_CMD)]
    vol = [c for c in stuck if c.startswith(VOLATILE_CMD)]
    return hard, vol


def report_verify(recs, planned, installed=None):
    """適用後にもう一度観測して、残差と『効かなかった』を報告する。"""
    pkgs, dis, wht, bkt, ops, _ = probe()
    residual, stuck = applied_effect(recs, planned, (dis, wht, bkt, ops), installed or set(pkgs))
    if not residual:
        print("--- 検証: 残差 0 本 ---")
        return residual, stuck
    print("--- 検証: 適用後に残った差分 %d 本 ---" % len(residual))
    if not stuck:
        print("  適用した %d 本はすべて効いた（残りは揮発層の振動）" % len(planned))
        return residual, stuck
    hard, vol = classify_stuck(stuck)
    if vol:
        print("  揮発で書き戻された（異常ではない）: %d 本" % len(vol))
        for c in vol[:5]:
            print("    " + c)
        if len(vol) > 5:
            print("    ... 他 %d 本" % (len(vol) - 5))
    if hard:
        print("  永続なのに効かなかった（本当の失敗）: %d 本" % len(hard))
        for c in hard[:10]:
            print("    " + c)
    else:
        print("  永続コマンドの失敗は 0 本")
    return residual, stuck


def apply_measure(lines, do_kill=True, settle=8.0, cmd_settle=2.0):
    """コマンドを適用し、『層変更の効果』と『掃除の効果』を分けて計測する。

    非root では dmesg も LMKD のログも読めないので、前後の差分が唯一の物証になる。
    だが am kill-all を同じバッチに混ぜると、解放が層変更のせいなのか
    掃除のせいなのか区別できない。だから2段で測る。

    戻り値: (before, after_cmds, after_kill)。do_kill=False なら after_kill は after_cmds。
    """
    b = metrics()
    if lines:
        rish("; ".join(lines))
        time.sleep(cmd_settle)
    m1 = metrics()
    if not do_kill:
        return b, m1, m1
    # plan が 0 本でも掃除は撃つ。撃たないと掃除の効果が測れない
    rish("am kill-all")
    mark_kill()
    time.sleep(max(0.0, settle - cmd_settle))
    return b, m1, metrics()


def save(recs, path=None):
    path = path or TSV
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write("# layer\tpkg\taction\trisk\timpact\n")
        # action は層から導出する。古い tsv の残留値を引き継がない
        f.writelines("%s\t%s\t%s\t%d\t%s\n" % (L, p, ACTION.get(L, a), r, imp)
                     for L, p, a, r, imp in recs)

def load(path=None):
    path = path or TSV
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        raw = fh.read().splitlines()
    recs = []
    for line in raw:
        if not line or line.startswith("#"):
            continue
        c = line.split("\t")
        while len(c) < 5:
            c.append("")
        recs.append([c[0], c[1], c[2], int(c[3] or 1), c[4]])
    return recs

# ---- step2: 行組み立て純関数 (描画内容の決定のみを担い curses を触らない) ----
# attrs は "lp:N" / "bold" / "dim" / "reverse" / "underline" を "+" 連結した
# 文字列。curses の bit への畳み込みは _paint() が行う。

def disp_width(s):
    """端末占有桁数。east_asian_width の W/F を2、他を1として合計する。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def truncate(s, width):
    """表示幅 width に収め、溢れる場合は末尾を "…" にして最長の接頭辞を返す。"""
    if disp_width(s) <= width:
        return s
    out, used = [], 0
    for ch in s:
        cw = disp_width(ch)
        if used + cw > width - 1:
            break
        out.append(ch)
        used += cw
    return "".join(out) + "…"


def header_rows(recs, cur_l=0, focus=0, staged_n=0):
    """左ペイン (LAYERS 見出し / 層行 / staged 行) と右パンのヘッダ+説明行。

    [(y, x, text, attrs)] を返す。層行の色は lp=i+1、D 層は常に dim、
    選択行は focus==0 なら reverse、focus==1 なら bold。
    """
    cnt = {}
    for r in recs:
        cnt[r[0]] = cnt.get(r[0], 0) + 1
    rows = [(0, 1, "LAYERS", "bold")]
    for i, L in enumerate(LAYERS):
        at = ["lp:%d" % (i + 1)]
        if L == "D":
            at.append("dim")
        if i == cur_l:
            at.append("reverse" if focus == 0 else "bold")
        rows.append((2 + i, 1, "%-3s %-12s %4d" % (L, TITLE[L], cnt.get(L, 0)),
                     "+".join(sorted(at))))
    rows.append((3 + len(LAYERS), 1, "staged: %d" % staged_n, "bold"))
    cl = LAYERS[cur_l]
    rows.append((0, 34, "%s  %s  (%d)" % (cl, TITLE[cl], cnt.get(cl, 0)), "bold"))
    rows.append((1, 34, DESC[cl], "dim"))
    return rows


def list_row(mark, pkg, width, changed, selected, pair=1, dim=False):
    """リスト行1行分の (text, attrs)。changed→underline、selected→reverse。

    pkg は表示幅 width に truncate する。
    """
    at = ["lp:%d" % pair]
    if dim:
        at.append("dim")
    if changed:
        at.append("underline")
    if selected:
        at.append("reverse")
    return "%-3s %s" % (mark, truncate(pkg, width)), "+".join(sorted(at))


def footer_rows(sel_rec, staged_n, status, width, h, mark="!"):
    """下部3行 (IMPACT / 明細 / status) の [(y, x, text, attrs)]。

    明細行の mark は呼び出し側の値をそのまま使う。現状、選択行の risk
    ではなく最後に描画したリスト行の mark が流用される既有挙動であり、
    step3 で選択行から作り直す (staged_n は表示には使わない予約引数)。
    """
    L, p, a, _r, imp = sel_rec
    return [
        (h - 3, 1, truncate("IMPACT: " + (imp or "-"), width - 2), "bold"),
        (h - 2, 1, truncate("pkg=%s layer=%s action=%s risk=%s" % (p, L, a, mark),
                            width - 2), ""),
        (h - 1, 1, truncate(status, width - 2), "dim"),
    ]


def _paint(attrs):
    """attrs 文字列 ("lp:2+underline" 等) を curses の bit に畳む。

    A_* の実値は ncurses 構成依存なので、呼び出し時に参照する
    (import 時に焼くとテストの curses patch が効かない)。
    """
    bits = {"bold": curses.A_BOLD, "dim": curses.A_DIM,
            "reverse": curses.A_REVERSE, "underline": curses.A_UNDERLINE}
    at = 0
    for tok in attrs.split("+"):
        if not tok:
            continue
        if tok.startswith("lp:"):
            at |= curses.color_pair(int(tok[3:]))
        else:
            at |= bits[tok]
    return at


def ui(recs, orig):
    curses.wrapper(_ui, recs, orig)

def _ui(std, recs, orig):
    curses.start_color()
    curses.use_default_colors()
    curses.curs_set(0)
    for i, c in enumerate([curses.COLOR_MAGENTA, curses.COLOR_CYAN, curses.COLOR_YELLOW,
                           curses.COLOR_GREEN, curses.COLOR_RED, curses.COLOR_RED,
                           curses.COLOR_WHITE]):
        curses.init_pair(i + 1, c, -1)
    cur_l, cur_p, focus = 0, 0, 0
    status = "space=cycle  a=apply  A=apply all staged  w=save  R=re-assert  tab=panel  q=quit"
    while True:
        std.erase()
        h, w = std.getmaxyx()
        grp = {L: [] for L in LAYERS}
        for i, (L, _p, _a, _r, _imp) in enumerate(recs):
            grp.setdefault(L, []).append(i)
        staged = sum(1 for L, p, a, r, imp in recs if orig.get(p) != L)
        for y, x, text, attrs in header_rows(recs, cur_l=cur_l, focus=focus, staged_n=staged):
            std.addstr(y, x, text, _paint(attrs))
        cl = LAYERS[cur_l]
        lst = grp.get(cl, [])
        if lst and cur_p >= len(lst):
            cur_p = len(lst) - 1
        vis = max(1, h - 5)
        top = max(0, min(cur_p - vis // 2, max(0, len(lst) - vis)))
        mark = "!"
        for k in range(vis):
            if top + k >= len(lst):
                break
            idx = lst[top + k]
            L, p, a, r, imp = recs[idx]
            mark = "!!!" if r >= 3 else ("!!" if r == 2 else "!")
            text, attrs = list_row(mark, p, max(1, w - 40), orig.get(p) != L,
                                   top + k == cur_p and focus == 1,
                                   pair=LAYERS.index(L) + 1, dim=(L == "D"))
            std.addstr(2 + k, 34, text, _paint(attrs))
        if lst:
            # step3: mark 残骸 (明細行の risk= が選択行ではなく最後のリスト行の mark)
            for y, x, text, attrs in footer_rows(recs[lst[cur_p]], staged, status, w, h,
                                                 mark=mark):
                std.addstr(y, x, text, _paint(attrs))
        else:
            std.addstr(h - 1, 1, truncate(status, w - 2), _paint("dim"))
        std.refresh()
        ch = std.getch()
        if ch in (ord("q"), 27):
            save(recs)
            return
        elif ch in (curses.KEY_UP, ord("k")):
            if focus == 0:
                cur_l = (cur_l - 1) % len(LAYERS)
                cur_p = 0
            else:
                cur_p = max(0, cur_p - 1)
        elif ch in (curses.KEY_DOWN, ord("j")):
            if focus == 0:
                cur_l = (cur_l + 1) % len(LAYERS)
                cur_p = 0
            else:
                cur_p = min(max(0, len(lst) - 1), cur_p + 1)
        elif ch == 9:
            focus = 1 - focus
        elif ch == curses.KEY_LEFT:
            focus = 0
        elif ch == curses.KEY_RIGHT:
            focus = 1
        elif ch == ord(" "):
            if focus == 1 and lst:
                idx = lst[cur_p]
                nxt = LAYERS[(LAYERS.index(recs[idx][0]) + 1) % len(LAYERS)]
                recs[idx][0] = nxt
                recs[idx][2] = ACTION[nxt]
                recs[idx][3] = risk_of(nxt, recs[idx][1])
                nl = [i for i, r2 in enumerate(recs) if r2[0] == nxt]
                cur_l = LAYERS.index(nxt)
                cur_p = nl.index(idx) if idx in nl else 0
                status = "staged %s -> %s   (space=cycle  a=apply)" % (recs[idx][1], nxt)
        elif ch == ord("a"):
            if focus == 1 and lst and orig.get(recs[lst[cur_p]][1]) != recs[lst[cur_p]][0]:
                idx = lst[cur_p]
                if recs[idx][3] >= 3:
                    std.addstr(h - 1, 1, "DANGER risk>=3 -press y to confirm"[:w - 2],
                               curses.A_REVERSE)
                    std.refresh()
                    if std.getch() not in (ord("y"), ord("Y")):
                        continue
                std.addstr(h - 1, 1, "working..."[:w - 2], curses.A_REVERSE)
                std.refresh()
                st = current_state()
                pl = plan_lines([recs[idx]], st)
                b, m1, m2 = apply_measure(pl, settle=3.0)
                orig[recs[idx][1]] = recs[idx][0]
                if pl:
                    status = "%s -> %s  %dcmd  cmd %+.1fMB / kill %+.1fMB" % (
                        recs[idx][1], recs[idx][0], len(pl),
                        (m1.get("avail_kb", 0) - b.get("avail_kb", 0)) / 1024.0,
                        (m2.get("avail_kb", 0) - m1.get("avail_kb", 0)) / 1024.0)
                else:
                    status = "%s already at %s (no command needed)" % (recs[idx][1], recs[idx][0])
                save(recs)
        elif ch == ord("w"):
            save(recs)
            status = "saved -> " + TSV
        elif ch == ord("A"):
            staged = [r for r in recs if orig.get(r[1]) != r[0]]
            if staged:
                std.addstr(h - 1, 1, ("applying %d staged..." % len(staged))[:w - 2],
                           curses.A_REVERSE)
                std.refresh()
                st = current_state()
                pl = plan_lines(staged, st)
                b, m1, m2 = apply_measure(pl, settle=3.0)
                for r in staged:
                    orig[r[1]] = r[0]
                save(recs)
                status = "applied %d staged  %dcmd  cmd %+.1fMB / kill %+.1fMB" % (
                    len(staged), len(pl),
                    (m1.get("avail_kb", 0) - b.get("avail_kb", 0)) / 1024.0,
                    (m2.get("avail_kb", 0) - m1.get("avail_kb", 0)) / 1024.0)
        elif ch == ord("R"):
            std.addstr(h - 1, 1, "re-asserting..."[:w - 2], curses.A_REVERSE)
            std.refresh()
            st = current_state()
            pl = plan_lines(recs, st)
            b, m1, m2 = apply_measure(pl, settle=3.0)
            for L, p, _a, _r, _imp in recs:
                orig[p] = L
            status = "re-asserted %d cmd  cmd %+.1fMB / kill %+.1fMB" % (
                len(pl), (m1.get("avail_kb", 0) - b.get("avail_kb", 0)) / 1024.0,
                (m2.get("avail_kb", 0) - m1.get("avail_kb", 0)) / 1024.0)
            save(recs)

def diff_waived():
    """諦め済みに分類する個体の包含集合。

    no_bucket_hold（bucket を書き戻される個体）と l0_system_pinned
    （フレームワーク設定が whitelist を主張し - で除去できない個体）。
    どちらも engine が意図的に戦わない相手。
    """
    return _quirks_list("no_bucket_hold") | _quirks_list("l0_system_pinned")


def diff_counts(ch, waived=frozenset()):
    """(未インストール, 意志不在, 諦め済み, 実残差) を数える。

    右列(now)が "-" は未インストール、左列(will)が "-" は意志不在。
    両列が存在し waived(no_bucket_hold 等の包含集合)に載る個体は諦め済み:
    engine が意図的に戦わない相手なので実残差から除く。
    分類は (pkg, 層, 層) の完全一致のみ。前方一致では寄せない。
    """
    gone = sum(1 for _p, _a, b in ch if b == "-")
    extra = sum(1 for _p, a, b in ch if a == "-" and b != "-")
    rest = [c for c in ch if c[1] != "-" and c[2] != "-"]
    waived_n = sum(1 for c in rest if c[0] in waived)
    return gone, extra, waived_n, len(rest) - waived_n


def diff_view(ch, show_all=False, residual_only=False, waived=frozenset()):
    """表示する行を選ぶ。集計(diff_counts)は常に ch 全体に対して行う。

    --residual は engine が戦うべき実残差だけ。諦め済みは通常表示 / --all
    ではそのまま出す（視認はできる、数えない）。
    """
    if residual_only:
        return [c for c in ch if c[1] != "-" and c[2] != "-"
                and c[0] not in waived]
    if not show_all:
        return [c for c in ch if c[2] != "-"]
    return list(ch)


def _build_parser():
    """St1b: subparsers 化。--state は親 (common) 定義を main と全サブに
    parents= で渡す (argparse はグローバルオプションをサブコマンド後に
    取れないため)。後勝ちで解決される。--json は現行の到達範囲を保存する
    (JSON 生成は plan 共有ブロック内の1箇所のみ。plan/apply/reapply の
    3cmd が今日も同じ出力を作る)。usage 文言は St1c で ./layers 表記に改修済み。
    """
    common = argparse.ArgumentParser(add_help=False)
    # default は SUPPRESS: 子パーサの default=None がサブコマンド前に
    # 指定した --state を上書きしてしまう (py3.14 argparse) のを防ぐ。
    # 未指定時は getattr 側で None に落とし、後勝ちはそのまま効く。
    common.add_argument("--state", metavar="DIR", default=argparse.SUPPRESS)
    ap = argparse.ArgumentParser(prog="layerctl", parents=[common])
    sub = ap.add_subparsers(dest="cmd")

    for name in ("snapshot", "seed", "verify", "profile"):
        sub.add_parser(name, parents=[common])

    p = sub.add_parser("diff", parents=[common])
    p.add_argument("--all", action="store_true")
    p.add_argument("--residual", action="store_true")

    for name in ("plan", "apply", "reapply"):
        p = sub.add_parser(name, parents=[common])
        # --json / --no-kill / --repeat は 3cmd 共通で登録する。旧実装は
        # `in sys.argv` の全体照合だったため plan --repeat 3 のような
        # 組み合わせも受理・無視されており、受理面を保存する
        # (--json は plan JSON 生成ブロックで消費。旧 apply --json は
        # 「JSON 表示 → 実 apply」だったのをそのまま保存する)
        p.add_argument("--json", action="store_true")
        p.add_argument("--no-kill", action="store_true")
        p.add_argument("--repeat", type=int, default=None)

    p = sub.add_parser("import", parents=[common])
    p.add_argument("file")
    p.add_argument("--as", dest="as_layer", type=str.upper, default=None)
    p.add_argument("--dry", action="store_true")
    return ap


def main(argv=None):
    ap = _build_parser()
    try:
        args = ap.parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as e:
        # --help/-h: 従来どおり出力して None を返す (終了コードでは無い)。
        # 未知サブコマンド等のエラーは非ゼロのまま伝播させる。
        if e.code:
            raise
        return None
    _setup(getattr(args, "state", None))
    if args.cmd == "import":
        path = args.file
        if args.as_layer is not None and args.as_layer not in LAYERS:
            print("unknown layer: " + args.as_layer); return
        try:
            new = import_recs(path, args.as_layer)
        except (OSError, ValueError) as e:
            print("cannot read: %s" % e); return
        if not new:
            print("no packages parsed from " + path); return
        old = load() or []
        merged = merge_recs(old, new)
        print("imported %d entries from %s (as=%s)" % (len(new), path, args.as_layer or "verdict"))
        for k, v in collections.Counter(r[0] for r in new).most_common():
            print("  %-3s %d" % (k, v))
        print("will: %d -> %d records" % (len(old), len(merged)))
        if args.dry:
            return
        save(merged)
        print("saved -> " + TSV)
        return

    if args.cmd == "profile":
        from .profiles import names
        print("active profile : %s" % PROFILE.NAME)
        print("desc           : %s" % PROFILE.DESC)
        print("state dir      : %s" % SDIR)
        print("available      : %s" % ", ".join(names()))
        print("quirks:")
        for k, v in sorted(PROFILE.QUIRKS.items()):
            print("  %-28s %s" % (k, v))
        return
    if args.cmd in ("snapshot", "seed"):
        pkgs, dis, wht, bkt, ops, rsn = probe()
        recs = infer(pkgs, dis, wht, bkt, ops, rsn)
        if args.cmd == "seed":
            save(recs, TSV)
            print("seed -> " + TSV)
            return
        save(recs, OBS)
        seeded = False
        if not os.path.exists(TSV):
            save(recs, TSV)
            seeded = True
        print("observed -> " + OBS + ("   (seeded " + TSV + ")" if seeded else ""))
        n = {L: 0 for L in LAYERS}
        for L, _p, _a, _r, _imp in recs:
            n[L] += 1
        for L in LAYERS:
            print("  %-3s %-12s %4d" % (L, TITLE[L], n[L]))
        return
    if args.cmd == "diff":
        recs = load()
        if recs is None:
            print("no " + TSV); return
        pkgs, dis, wht, bkt, ops, rsn = probe()
        now = {r[1]: r[0] for r in infer(pkgs, dis, wht, bkt, ops, rsn)}
        will = {r[1]: r[0] for r in recs}
        ch = [(p, will.get(p, "-"), now.get(p, "-"))
              for p in sorted(set(will) | set(now)) if will.get(p) != now.get(p)]
        gone_n, extra_n, waived_n, resid_n = diff_counts(ch, diff_waived())
        shown = diff_view(ch,
                          show_all=args.all,
                          residual_only=args.residual,
                          waived=diff_waived())
        print("diff: %d (未インストール %d / 意志不在 %d / 諦め済み %d / 実残差 %d)"
              % (len(ch), gone_n, extra_n, waived_n, resid_n))
        if gone_n and not args.residual:
            print("  未インストール（意志にのみ存在、--all で表示）: %d" % gone_n)
        for p, a, b in shown:
            print("  %-3s -> %-3s  %s" % (a, b, p))
        return
    if args.cmd in ("plan", "apply", "reapply"):
        recs = load()
        if recs is None:
            print("no " + TSV)
            return
        pkgs, dis, wht, bkt, ops, rsn = probe()
        st = (dis, wht, bkt, ops)
        lines = plan_lines(recs, st, set(pkgs))
        if args.json:
            print(json.dumps(plan_json(recs, st, PROFILE.NAME,
                                       getattr(_T, "name", "") or "",
                                       installed=set(pkgs), state_dir=SDIR),
                             ensure_ascii=False, indent=2))
        else:
            print("planned: %d commands (recs=%d)" % (len(lines), len(recs)))
            c = collections.Counter(x.split()[0] for x in lines)
            for k, v in c.most_common():
                print("  %-10s %d" % (k, v))
        with open(PLAN_TXT, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        if not args.json:
            print("plan -> " + PLAN_TXT)
        if args.cmd == "plan":
            return
        if args.repeat is not None:
            n = max(1, args.repeat)  # type=int 済み (不正値は argparse が exit 2)
            print("--- 計測の前提 ---")
            print("  " + baseline_line(metrics(), since_last_kill()))
            b, m1, _ = apply_measure(lines, do_kill=False)
            print("applied %d commands" % len(lines))
            print("--- delta: layer commands only ---")
            show_delta(b, m1)
            print("--- am kill-all x%d (掃除の分。中央値で見る) ---" % n)
            ds = sample_kill(n)
            for i, d in enumerate(ds, 1):
                print("  %2d回目  MemAvailable %+8.1f MB" % (i, d))
            print("  中央値 %+.1f MB  /  最小 %+.1f  /  最大 %+.1f"
                  % (median(ds), min(ds), max(ds)))
            report_verify(recs, lines)
            return
        print("--- 計測の前提 ---")
        print("  " + baseline_line(metrics(), since_last_kill()))
        b, m1, m2 = apply_measure(lines, do_kill=not args.no_kill)
        print("applied %d commands" % len(lines))
        print("--- delta: layer commands only (MemAvailable + = freed) ---")
        show_delta(b, m1)
        if m2 is not m1:
            print("--- delta: after am kill-all (掃除の分。層変更とは別物) ---")
            show_delta(m1, m2)
        report_verify(recs, lines)
        return
    if args.cmd == "verify":
        recs = load()
        if recs is None:
            print("no " + TSV)
            return
        pkgs, dis, wht, bkt, ops, rsn = probe()
        lines = plan_lines(recs, (dis, wht, bkt, ops), set(pkgs))
        report_verify(recs, lines)
        return
    recs = load()
    if recs is None:
        print("run: ./layers snapshot")
        return
    orig = {p: L for L, p, a, r, imp in recs}
    ui(recs, orig)

if __name__ == "__main__":
    main()
