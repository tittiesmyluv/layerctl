# layerctl

[English](https://github.com/tittiesmyluv/layerctl/blob/main/README.en.md) | 日本語

![ci](https://github.com/tittiesmyluv/layerctl/actions/workflows/ci.yml/badge.svg)
[![PyPI](https://img.shields.io/pypi/v/layerctl)](https://pypi.org/project/layerctl/)

**layerctl** は、非 root の Android 端末の全パッケージを 7 つの待機層に分類し、
意志(`layers.tsv`)と観測(`layers.observed.tsv`)の**差分だけ**を適用する CLI だ。
層コマンドの効果と掃除(`am kill-all`)の効果を**分けて実測**し、数字で報告する。

**誰向け**: バッテリ持ちは磨きたいが root は取らず、全面削除(Canta/UAD)にも預けたくない人。
**何ではない**: root は要求しない。既存の su 環境を直す道具でもない。Canta/UAD の代替でも、
置き換えもしない — 個々の操作は既存ツールと重なる(内訳は「既存ツールとの関係」節)。
D 層は root が要るので、非 root では表示だけになる。

![layerctl dashboard](https://raw.githubusercontent.com/tittiesmyluv/layerctl/main/assets/dashboard.svg)

同梱の `layers.tsv` は UAD 由来の汎用初期値で、**あなたの端末を知らない**。まず `snapshot` → `seed`
で自分の端末の意志を作るのが正規の手順だ。他機種の意志で `apply` しても、意志に無いインストール済み
アプリは差分に出続ける — `seed` で消える。`plan` は installed で絞るので実行は安全。

未 `seed` の状態で `diff` を打つと、意志に無い 372 本と未インストール 222 本が差分として並ぶ
(2026-12-04 実測、計 598)。故障ではなく「意志が未定義」の表示で、`seed` 一発で 0 に収束する。

## 効果: 2段で測る

非root では `dmesg` も LMKD のログも読めない。プロセスが何MB解放されたかを知る手段が無い。
**だから適用前後の差分が唯一の物証になる。** ただし `am kill-all` を同じバッチに混ぜると、
解放が層変更のせいなのか掃除のせいなのか区別できない。そこで `apply` は2段で測る:

1. 層コマンドだけを適用 → 計測(層変更そのものの効果)
2. `am kill-all` → 計測(掃除の効果)

`--no-kill` で2段目を止められる。

### 実測: 層コマンドのみ — 小さく、向きも一定しない

| 端末 | RAM | 空き | procs | 中身 | MemAvailable | SwapFree |
|---|---|---|---|---|---|---|
| Pixel 6 Pro | 12.0 GB | 68% | 700 | am 14 | −40.9 / −3.2 / −1.7 MB | ±0 |
| AQUOS wish3 | 3.6 GB | 28% | 1257 | pm 167 他 | +70.4 MB | +316.3 MB |
| Galaxy A25 | 3.5 GB | 25% | 827 | am 18 / pm 2 | +36.5 MB | −60.2 MB |

`pm disable-user` が167本ある wish3 だけはっきりプラス(+70.4 MB)。だが A25 は `pm` が2本でも
+36.5 MB、Pixel は `pm` ゼロで −40.9 MB。**±40 MB の範囲で、向きは安定しない。**
層コマンドを「解放装置」と呼ぶのは無理がある。

`am kill-all` は別物で、初回だけ大きく効き、以降は減衰する。初回 **+1211.7 MB**(Pixel 6 Pro)に
対し、収束後の中央値は +1.6 MB、最小は −337.2 MB(wish3)まで振れる。全表・旧計測・読み方は
[docs/measurements.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/measurements.md)。

## アーキテクチャ

~~~mermaid
flowchart LR
  subgraph host["ホスト: Termux / macOS / Linux"]
    TUI["layerctl.tui<br/>層スイッチボード"]
    STAT["layerctl.stat<br/>ライブダッシュボード"]
    CORE["layerctl.core<br/>detect / snapshot / rates"]
    PROF["layerctl.profiles/<br/>端末固有データ + QUIRKS"]
  end
  subgraph dev["Android 端末 (非root)"]
    RISH["rish (Shizuku)"]
    ADB["adbd (USB)"]
    SU["su (任意)"]
    SH["/system/bin/sh uid 2000"]
  end
  TUI --> CORE
  STAT --> CORE
  TUI --> PROF
  CORE -->|自動選択| RISH
  CORE -->|自動選択| ADB
  CORE -->|自動選択| SU
  RISH --> SH
  ADB --> SH
  SU --> SH
  SH --> API["pm / cmd appops / dumpsys / deviceidle"]
~~~

本体は端末を知らない。輸送層とプロファイルの両方が差し替え可能で、
`layerctl.tui` と `layerctl.stat` は `layerctl.core` の口だけを見る。

## 必要環境

- Android 11 以上
- `python3`（標準ライブラリのみ。依存なし）
- 輸送層のいずれか:
  - `rish`（Shizuku を起動し `~/rish` に配置 + `chmod +x`）— 端末上で完結
  - `adb`（USB デバッグ）— PC から。`ANDROID_SERIAL` でデバイスを固定
    - macOS: `brew install android-platform-tools` などで導入。初回は端末側で RSA 承認が要る
  - `su`（root 経由。adb があれば `adb -s <serial> exec-out "su -c '<cmd>'"`。Termux 同居で固定するなら `VENICE_SU_LOCAL=1`）
    - `su 0 id` は対話プロンプトに落ちる個体がある。`su -c` を使え
- root 不要

## 層モデル

| 層 | 名前 | 意味 | 適用コマンド | 持続性 |
|---|---|---|---|---|
| 0 | untouchable | 不可侵 / Doze 保護 | `dumpsys deviceidle whitelist +` | 持続 |
| A | daily | 常用 / 制限を解除 | `appops allow` + bucket を `working_set` へ戻す | 揮発 |
| B1 | throttled | 通知遅延可 | `appops ignore` + `bucket restricted` | 揮発 |
| B2 | frequent | 通知維持 | `appops allow` + `bucket frequent` | 揮発 |
| C1 | dead | 無効化 | `pm disable-user --user 0` | 持続 |
| C2 | pinned | 殺せないので縛る | `appops ignore` + `bucket restricted` | 揮発 |
| D | greyout | 手が届かない（root 必須） | — | 対象外 |

`0` と `C1` は `pm disable-user` と `deviceidle whitelist` で書かれるため
**OTA 以外で崩れない**。`A` `B1` `B2` `C2` は bucket 系で**揮発する**。
だから `--reapply` は収束演算ではなく**再主張**であり、残差は常に数本残って振動する。

`D` は root が要るため非rootでは1本もコマンドを出さない。**表示専用の層**として数え、
`plan` の対象からは外れる。

## 既存ツールとの関係

正直に書く。個々の操作は既存ツールと重なっている — 対応表は [docs/comparison.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/comparison.md)。

**重なっていないのはモデルのほう:**

| 性質 | 既存 | layerctl |
|---|---|---|
| 全パッケージを層に固定した「意志」を持つ | — | `layers.tsv` |
| 意志と観測を分離する | — | `layers.observed.tsv` |
| 差分だけを適用する | — | `plan` / `apply` |
| 適用の効果を実測で報告する | — | `apply` の2段計測 |
| 端末固有データをコードから追い出す | — | `layerctl.profiles/` + `QUIRKS` |
| 輸送層を等価に抽象する | どれか1経路に固定 | rish / adb / su |

要するに **部品は既製品、組み立て方が新しい。** Greenify の代替ではなく
「Android のアプリ層を宣言的に管理する」道具として使え。

## 使い方

~~~sh
pipx install layerctl
layerctl profile     # 使用中のプロファイルと能力検出を表示
layerctl snapshot    # 現状を走査して layers.observed.tsv に記録（layers.tsv は不変）
layerctl seed        # 観測を layers.tsv（意志）へ昇格
layerctl diff        # 意志と観測のズレだけ表示
layerctl plan        # 差分コマンドだけ抽出。実行しない
layerctl apply       # 差分を適用。層コマンドのみ / kill-all 後の2段で計測
layerctl verify      # 適用結果を read-back 検証。永続の失敗と揮発の書き戻しを分ける
layerctl reapply     # 全件を再主張（OTA 後の復旧用）
layerctl import f    # 外部の debloat リストを取り込む（UAD JSON / TSV / プレーン）
layerctl             # TUI（引数なしで起動）
~~~

ライブダッシュボードは `layerctl-stat`。

### ソースから（開発者向け）

~~~
git clone https://github.com/tittiesmyluv/layerctl && cd layerctl
./layers profile     # 使用中のプロファイルと能力検出を表示
./layers snapshot    # 現状を走査して layers.observed.tsv に記録（layers.tsv は不変）
./layers seed        # 観測を layers.tsv（意志）へ昇格
./layers diff        # 意志と観測のズレだけ表示
./layers plan        # 差分コマンドだけ抽出。実行しない
./layers apply       # 差分を適用。層コマンドのみ / kill-all 後の2段で計測
./layers verify      # 適用結果を read-back 検証。永続の失敗と揮発の書き戻しを分ける
./layers reapply     # 全件を再主張（OTA 後の復旧用）
./layers import f    # 外部の debloat リストを取り込む（UAD JSON / TSV / プレーン）
./layers             # TUI
~~~

`apply` は適用後に read-back して検証する。**揮発コマンドが書き戻されたのか、
永続コマンドが本当に効かなかったのかを分けて報告する**（揮発は異常ではない）。

~~~sh
./layers plan --json        # 差分を JSON で出す（他ツールから食える）
./layers apply --no-kill    # 掃除を撃たず、層コマンドだけ
./layers apply --repeat 7   # 掃除を7回サンプルして中央値・最小・最大を出す
./layers import f --as C1   # verdict を無視して全部 C1 として取り込む
./layers import f --dry     # プレビューのみ
~~~

ライブダッシュボード:

~~~
layerctl-stat          # curses。メモリ / swap / CPU / RX / TX をスパークライン表示
layerctl-stat --dump   # 1フレームを素テキストで（CI / 検品用）
~~~

TUI の操作:

| キー | 動作 |
|---|---|
| `j` `k` | 上下移動 |
| `tab` | 層パネル / パッケージパネルの切替 |
| `space` | 層を巡回（0→A→B1→B2→C1→C2→D→0） |
| `a` | 選択中の1本を適用（risk>=3 は `y` 確認） |
| `A` | staged 全件を一括適用 |
| `w` | layers.tsv に保存 |
| `R` | 全件を再主張 |
| `q` | 保存して終了 |

## 既知の限界

- bucket 系の層は揮発する。システムが予測・時間切れ・利用検知で書き戻す
- 保護パッケージ（fmm / kgclient / knox.cloudmdm）は `restricted` を保持しない
- `EXEMPTED` は doze whitelist と同義ではない
- OTA は `appops` をリセットする。`--reapply` で復旧する
- `layers.tsv` は**意志**。`snapshot` は書き換えず、観測は `layers.observed.tsv` に隔離される
- `seed` 直後の初回 `plan` は、bucket5(EXEMPTED) を whitelist へ昇格させる一回性の
  正規化を含む。適用後は 0 に収束する（実測: 116 cmd → 0）
- 書き戻される個体は `QUIRKS.no_bucket_hold` に記録し、bucket の主張を諦める。
  SC-53F では93本を実測で特定した。諦めた分だけ `plan` は 0 に収束する
- `verify` の『揮発で書き戻された』は異常ではない。`am set-standby-bucket` と
  `cmd appops set` は Android が書き戻す。`pm disable-user` と
  `deviceidle whitelist` は持続するので、こちらが残ったときだけ本当の失敗
- 意志は端末固有。`plan` は installed で絞る（`diff` は未インストール分を別枠で件数出し）

## 実測で確定した地雷

実機で確定した地雷 — rish は `2>&1` と `</dev/null` が必須、`timeout` は `--foreground`、
`dumpsys euicc` は `econtroller`、`enabled=4` への `pm enable` は monkey で `4→0` に落としてから。
全表は [docs/transport.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/transport.md)。輸送層を触る前に一度読め。

## 移植

端末固有データは **`src/layerctl/profiles/` の1ファイルだけ**。`layerctl.tui` 本体は端末を知らず、輸送層も `layerctl.core.detect()` に閉じている。
`generic.py` を雛形に固有値を埋めると `MATCH_MODEL` / `MATCH_PLATFORM` の一致で自動選択され、外れれば `generic` に落ちる。
手順と欄の意味は [docs/porting.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/porting.md)。

~~~
cp src/layerctl/profiles/generic.py src/layerctl/profiles/pixel9.py
~~~

## License

MIT
