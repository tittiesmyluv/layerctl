# プロファイルの移植

端末固有データは `src/layerctl/profiles/` の1ファイルに閉じる。本体（`layerctl.tui` / `layerctl.core`）は端末を知らない。

## 手順

~~~
cp src/layerctl/profiles/generic.py src/layerctl/profiles/pixel9.py
~~~

`generic.py` を雛形に次の欄を埋める:

| 欄 | 意味 |
|---|---|
| NAME | プロファイル名。照合に使われる（例: `pixel9`） |
| DESC | 表示用の説明 |
| MATCH_MODEL | `ro.product.model` の部分一致候補（タプル） |
| MATCH_PLATFORM | `ro.board.platform` の部分一致候補（タプル） |
| D_HARD | 常に D 層（root 必須）へ固定するパッケージ |
| C2_HARD | `pm disable-user` を拒むため C2 へ固定するパッケージ |
| L0_HARD | system 接頭辞の whitelist 常駐パッケージ（非 root で除去不能、QUIRKS `l0_system_pinned` の素） |
| IMPACT | 無効化時の実害メモ |
| QUIRKS | 実機で踏んだ差異の吸収口 |

D_HARD / L0_HARD の既定値は `generic.py` を参照（`android` / `systemui` と phone / messaging / gms）。
QUIRKS は実機で踏んだものだけを足す。根拠なく緩めない。
`NAME_RULES` を書くと `src/layerctl/profiles/base.py` の規則より優先される。未知機向けの受け皿では空のまま base に任せるのが既定。

## 照合と輸送層

`MATCH_MODEL` か `MATCH_PLATFORM` が一致すれば自動選択され、どこにも一致しなければ
`generic` に落ちる。輸送層は `core.detect()` が rish / adb / su から自動選択する。
`VENICE_TRANSPORT=adb` で明示固定、Termux 同居で su を端末側へ固定するなら `VENICE_SU_LOCAL=1`。

## 意志は端末固有

同梱プロファイル: `sc53f` (Galaxy A25 5G) / `sh53d` (AQUOS wish3) / `generic`（未知機の受け皿）。

端末ごとの意志の実例は `docs/layers.sc53f.tsv` / `docs/layers.sh53d.tsv` / `docs/layers.raven.tsv`。
**意志は端末固有**なので、他機種の意志で `apply` すると未インストール分が差分に残る
（`plan` は installed で絞るので実行は安全）。別機種ではまず `seed` を打て。

輸送層と計測の落とし穴は [transport.md](transport.md)。実機で踏んだものだけを載せた。触る前に一度読め。