## 課題概要

`MultiResourceItemReaderBuilder` の strict モードを切り替えるメソッドが `setStrict(boolean)` という名前で、他のビルダーの命名規則と揃っていない、という課題です（[#5512](https://github.com/spring-projects/spring-batch/issues/5512)）。

Issue によると、`FlatFileItemReaderBuilder`、`StaxEventItemReaderBuilder`、`JsonItemReaderBuilder` など、Spring Batch の他のほぼすべてのビルダーは、`set` プレフィックスのない `strict(boolean)` を使っています。機能の不具合ではなく、API の一貫性と使い勝手の問題です。

**補足**

- **`MultiResourceItemReader`**: 複数のリソース（ファイルなど）を順に読み込む `ItemReader` です。個々のリソースの読み込みは、`delegate` に指定したリーダーに任せます。
- **strict モード**: 有効にすると、読み込むリソースが1つもない場合に `open()` で例外が発生します。既定値は `false` です。入力ファイルがないことを異常として検知したいバッチで `true` にします。

## 原因

`MultiResourceItemReaderBuilder` のメソッド名が、他のビルダーで使われている `set` なしの fluent な命名規則（メソッドチェーンでつなげて書くスタイル）に沿っていなかったためです。

`setStrict(boolean)` もビルダー自身を返すのでチェーンは可能ですが、次のように1つだけ名前の形が異なっていました。

```java
new MultiResourceItemReaderBuilder<Foo>()
    .name("reader")
    .delegate(fileReader)
    .resources(resources)
    .setStrict(true)   // ここだけ set が付く
    .build();
```

## 対応方針

[PR #5515](https://github.com/spring-projects/spring-batch/pull/5515) の差分では、`MultiResourceItemReaderBuilder` に `strict(boolean)` を追加し、既存の `setStrict(boolean)` を削除予定の非推奨にしています。

| メソッド | 変更前 | 変更後 |
|---|---|---|
| `strict(boolean)` | なし | 追加（`@since 6.1.0`） |
| `setStrict(boolean)` | 通常の公開メソッド | `@Deprecated(since = "6.1.0", forRemoval = true)` を付与し、Javadoc で `strict(boolean)` を代替として案内 |

どちらのメソッドも同じ `strict` フィールドに値を設定するため、strict モードの動作と既定値は変わりません。

### Issue 本文と差分の違い

Issue で提案された「`strict(boolean)` の追加」と「`setStrict(boolean)` の非推奨化」は、どちらも差分に反映されています。ただし、Issue の提案が後方互換性のための非推奨化にとどまるのに対し、差分では `forRemoval = true` を指定し、将来削除する予定であることまで示しています。削除されるバージョンは、Issue にも差分にも記載がありません。

### 利用者への影響と移行方法

ビルダーの呼び出しを次のように置き換えます。引数はそのままで構いません。

```java
// 変更前
.setStrict(true)

// 変更後（6.1.0 以降）
.strict(true)
```

- `setStrict(boolean)` は非推奨になった後も動作するため、アップグレードと同時に置き換えなくても処理は変わりません。ただし、削除予定なので早めの置き換えが無難です。
- `forRemoval = true` が付いた API を使うと、Java コンパイラは通常の非推奨より強い、削除予定の API としての警告を出します。`-Werror` などで警告をエラー扱いにしているビルドは、失敗する可能性があります。
- この差分で非推奨になったのは、ビルダー側の `setStrict(boolean)` だけです。リーダー本体の `MultiResourceItemReader#setStrict(boolean)` を直接呼んでいるコードは、置き換える必要はありません。

### テストで確認している内容

- **`testStrictMethodChaining`**: `strict(false)` を含むメソッドチェーンで `build()` が成功し、リーダー名が設定されること
- **`testSetStrictStillWorks`**: `setStrict(true)` でリソースが空の場合に、従来どおり `open()` が `IllegalStateException` をスローすること

なお、`strict(true)` で例外が発生することを直接確認するテストは、この差分には含まれていません。
