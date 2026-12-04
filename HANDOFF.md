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

## 残務(段3)

- ~~`diff` の内訳表示~~ → 実装済み(`77b93a5` 集計行 + `--residual`、`d51d067` 諦め済み分離)。
- ~~層0 からの降格が誰も撃たない穴~~ → 実装済み(`4311f90`)。意志0以外で whitelist 残留の
  個体に `dumpsys deviceidle whitelist -<pkg>` を出す。
- ~~rakuten_rcs の意志と profile の不整合~~ → 解消(`6a741b6`)。rakuten_rcs と
  LINE(jp.naver.line.android、意志不在だった) を意志 `0` に統一。同一矛盾の全数調査では
  phone / messaging / gms / shizuku(l0_force) はすべて意志 0 で整合していた。
- **system 接頭辞 whitelist の穴** → 実装済み(`f25a4dd`)。実測: managedprovisioning は
  `dumpsys deviceidle whitelist` 上 system / system-excidle 接頭辞のみで、
  `whitelist -` はサイレント no-op(user 添加分にしか効かない)。非 root では原理的に
  除去不能なので `QUIRKS.l0_system_pinned` を導入し、plan は出さず diff は諦め済み扱い。
- **段3 収束完了 (2026-12-04)**: `plan 0本` / `verify 残差 0本` /
  `diff: 598 (未インストール 222 / 意志不在 372 / 諦め済み 4 / 実残差 0)`。
  諦め済み4 = maps / documentsui / keep / managedprovisioning(bucket軸は no_bucket_hold、
  whitelist軸は l0_system_pinned)。snapshot 取得済み。tests 129 全緑。
- 401→600 問題は裁定済み: 旧ヘッダは既定表示(フィルタ後)行数、新ヘッダは和集合総数。
  旧実装の取りこぼしは不在(恒等式: 意志不在 == installed − will∧installed が成立)。
- transport.md へ enabled=4 の地雷を4列形式で追記(出典: README#実測で確定した地雷)。重複許容。
- `.clinerules` の RAG/SKILLS 節 TODO は他ワークスペースからの受取り待ち。
- 端末体感確認(Google 検索 widget / Discover への quicksearchbox / adservices 無効影響)は未実施。

## README 改稿(2026-12-04)

- README 改稿完了（292→211行）。冒頭に判定材料、詳細は docs/ へ
  （docs/{measurements,comparison,porting}.md 新設、transport.md は先行追記済み）。`637f1f6`
- 未決: quicksearchbox / mainline.adservices の C1 据え置き可否。体感確認待ち
- 未着手: README 英語版、パッケージ化
- 監視: com.google.android.apps.photos の appops/bucket が起動で書き戻る。頻発するなら no_bucket_hold へ
  （2026-12-04 に 2本の再主張を 1回観測、apply --no-kill で収束。plan 0 本に復済）

## 公開(v0.2.2、2026-12-04)

- 0.2.2 公開済み。PyPI description の相対リンクを絶対化、英語版(README.en.md)へ切替
  (`b8c7583`、タグ v0.2.2 → publish 成功。PyPI `relative: []` 確認済み)
- タグは v0.1.0〜v0.2.2 まで残置。Release は v0.2.2 / v0.2.1 / v0.1.0、v0.2.0 はタグのみ
- 公開面の監査は完了（README 描画・リンク・Release 描画・topics・LICENSE すべて OK）
- 次(未着手): TUI 描画の改修。ヘッダ情報、桁揃え、risk の色分け、状況依存フッタ。
  行組み立てを curses 非依存の純関数へ切り出してから着工
- 未了: Social preview の目視確認とアップロード（ユーザー作業、`out/social-preview.png` 使用）
- 未了: adservices の5分観察 → C1 据え置きか A 復帰の裁定（ユーザー作業）
- 投稿(X/Reddit/HN)は保留。本人が TUI を使い込んでから。HN は翌日 21:00–23:00 JST 待ち

