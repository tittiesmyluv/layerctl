"""state dir 解決 — 意志 / 観測 / 成果物の置き場を一元化する (St0)。

解決優先順位:
  1. --state DIR          (flag)
  2. LAYERCTL_HOME        (env)
  3. cwd                  (layers.tsv もしくは layers.observed.tsv があるとき限り)
  4. ($XDG_DATA_HOME | ~/.local/share)/layerctl/<profile>/    (無ければ作る)

副作用は mkdir と、意志が無い場合の同梱 layers.tsv 初回コピーのみ。
「意志を書き換えるのは seed だけ」という不変条件は崩さない:
state_dir 側のコピーは意志の不在を埋める初期配置であり、既存意志は触らない。

シム (layers) はリポジトリへ cd してから python3 を起動するため、プロセス cwd
はリポジトリになってしまう。そこで LAYERCTL_ORIG_CWD (cd 前に export 済み) が
env にあれば、それを cwd 規則と相対パス解決の基準に据え替える。
"""
import os
import shutil
from importlib.resources import files
from pathlib import Path

WILL_NAME = "layers.tsv"
OBS_NAME = "layers.observed.tsv"


def bundled_will():
    """同梱の初期意志 (UAD 由来の汎用値)。無い場合は明確なメッセージで落ちる。

    パッケージリソース経由で探す (wheel / editable / リポジトリ直いずれも
    filesystem 直)。as_file() を with で包んで外へ Path を返す書き方は
    一時実体の寿命保証が無くなるため使わない。filesystem backend 以外
    (例: zip 内リソース) は非対応 — 黙って壊れないよう明示的に落とす。
    """
    res = files(__package__)
    for cand in (res / WILL_NAME, res / "data" / WILL_NAME):
        if not cand.is_file():
            continue
        try:
            p = Path(os.fspath(cand))
        except TypeError:
            raise RuntimeError(
                "bundled %s is inside a non-filesystem container (zip) — "
                "extract the package first" % WILL_NAME
            )
        if p.is_file():
            return p
    raise RuntimeError(
        "bundled %s not found (looked in layerctl/ and layerctl/data/) — "
        "refusing to leave the state dir without a will" % WILL_NAME
    )


def _opt(v):
    """空文字 / 空白のみの env は未設定扱い。...//layerctl を作らない。"""
    return (v or "").strip() or None


def _anchored(raw, base):
    """expanduser 後も相対なら base (呼び出し元 cwd) 基準で解決する。"""
    p = Path(os.path.expanduser(raw))
    return p if p.is_absolute() else base / p


def state_dir(flag=None, env=None, cwd=None, scope=""):
    """状態ディレクトリを1つに決めて返す。mkdir と初回 seed を伴う。

    env に LAYERCTL_ORIG_CWD があれば (シムが cd 前に export する)、
    cwd 規則 (規則3) と相対 --state / LAYERCTL_HOME の基準をプロセス cwd
    からそこへ据え替える。未設定なら従来どおり cwd 引数 / プロセス cwd。
    """
    env = {} if env is None else env
    cwd = Path(cwd) if cwd is not None else Path.cwd()
    scope = (scope or "").strip()

    orig = _opt(env.get("LAYERCTL_ORIG_CWD"))
    base = Path(orig) if orig else cwd   # 規則3と相対解決の基準

    flag_d = _opt(flag)
    home = _opt(env.get("LAYERCTL_HOME"))
    if flag_d:                                                        # 1
        d = _anchored(flag_d, base)
    elif home:                                                        # 2
        d = _anchored(home, base)
    elif (base / WILL_NAME).is_file() or (base / OBS_NAME).is_file(): # 3
        d = base
    else:                                                             # 4
        xdg = _opt(env.get("XDG_DATA_HOME")) \
            or os.path.expanduser("~/.local/share")
        d = Path(xdg).joinpath(*[s for s in ("layerctl", scope) if s])
    d.mkdir(parents=True, exist_ok=True)
    _seed_initial_will(d)
    return d


def _seed_initial_will(d):
    """意志が無い場所にだけ同梱物を置く。2 回目以降は既存意志を温存する。"""
    will = d / WILL_NAME
    if will.exists():
        return
    shutil.copyfile(bundled_will(), will)
