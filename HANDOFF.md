# HANDOFF — layerctl (2026-12-04)

## 状態: 段1・段2 完了、残差 0 で収束済み

- 段1(enable 14本)完了: 9本は `pm enable` 直接成功、5本(enabled=4 DISABLED_UNTIL_USED)は
  `monkey -p <pkg> -c android.intent.category.LAUNCHER 1` で 4→0 に落としてから enable。
  無効件数 279 → 265 (-14)、全14本 `enabled=1`。
- 段2(apply --no-kill 28本)完了: 重Kill なし、MemAvailable +84.3MB。無効件数 265 → 269 (+4、
  期待どおり)。永続コマンド失敗 0。**現在の無効件数は 269。意志に無い個体の混入なし。**
- `./layers plan` = 0 本、`plan --json` の counts も 0。収束完了。
- HEAD と origin/main は同一(push 済み)。

## 今回確定したバグと修正(すべて push 済み)

1. `plan --json` の installed フィルタ未配線 → 配線(`946dfc9`)
2. 意志 C1 以外で観測無効時に `pm enable` 先行が欠落 → 修復(`3df1d09`)
3. `no_bucket_hold` が B1/C2 分岐にしか配線されておらず、A 層個体が working_set 再主張を
   無限に繰り返した → A 分岐に配線(`f749176`)。**appops allow は温存**(
   `181258c` で maps / documentsui / keep を `profiles/sc53f.py` の `no_bucket_hold` に記録)
4. B2 分岐も同穴(frequent 再主張の無限ループ潜在)→ 同形で配線(bucket 主張だけ諦め、
   appops allow は温存)

## 学び

- `enabled=4`(DISABLED_UNTIL_USED)は shell(uid 2000)の遷移許可集合 `{0,1,3}` 外。
  `pm enable` / `install-existing` / `pm disable-user` すべて SecurityException。
  正攻法は `monkey -p <pkg> -c android.intent.category.LAUNCHER 1` で 4→0 に落としてから
  `pm enable`(DISABLED_UNTIL_USED の「起動で有効化」仕様に沿う)。README 地雷表参照。
- `cmd package install-existing` は user 0 実体存在時、no-op で状態不変。
- `./layers diff` は和集合比較のため意志TSV外の観測個体がノイズとして出続ける
  (378行 = 未インストール222 + ノイズ + 真の残差)。収束指標は `plan` 出力が正。
- Shizuku/rish は本件の shell uid 制約バイパスに不適(uid 2000 で動くため)。別件として棚上げ。

## 残務(段3候補)

- `diff` の内訳表示(未インストール / 意志不在 / 実残差)。既定の挙動変更ではなく
  先頭に集計行を出す方向で検討。
- transport.md へ enabled=4 の地雷を4列形式で追記(出典: README#実測で確定した地雷)。重複許容。
- `.clinerules` の RAG/SKILLS 節 TODO は他ワークスペースからの受取り待ち。
- 揮発残差(maps / documentsui / keep の bucket)は `no_bucket_hold` 記録済みで主張しない運用に確定。
- 端末体感確認(Google 検索 widget / Discover への quicksearchbox / adservices 無効影響)は未実施。
