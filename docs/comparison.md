# 既存ツールとの操作対応表

個々の操作は既存ツールと重なっている。layerctl が他に無いのは**モデル**のほう
（README「既存ツールとの関係」節参照）。

| 操作 | 既存の代表 | layerctl |
|---|---|---|
| `pm disable-user` で無効化 | Canta / Universal Android Debloater NG / App Manager / ADB AppControl | C1層 |
| standby bucket の get/set | ADB-Application-Manager / App Manager | A / B1 / B2 / C2層 |
| `RUN_ANY_IN_BACKGROUND` | AppOpsX / Brevent / Greenify / SuperFreezZ / Hail | A / B1 / C2層 |
| doze whitelist | Naptime / Battery Guru | 0層 |
| 安全度バッジ付き一覧 | Canta（UAD リスト参照） | `risk` 列 |