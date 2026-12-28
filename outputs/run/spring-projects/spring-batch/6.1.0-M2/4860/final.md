*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:24:27に生成されました。*

# MongoCursorItemReaderBuilderとQueryを使用してビルドする際にsorts()メソッドによるSortの指定が強制される

## 課題概要

`MongoCursorItemReaderBuilder` に `Query` オブジェクトを渡して `MongoCursorItemReader` を組み立てるとき、実際には使われない `sorts()` の指定まで必須になっている、という不具合です（[#4860](https://github.com/spring-projects/spring-batch/issues/4860)）。

**補足**: `MongoCursorItemReader` は、MongoDB の検索結果をカーソルで順に読み取る `ItemReader` です。ビルダーでの検索条件の指定方法は2通りあります。

- `jsonQuery()`: 検索条件を JSON 文字列で指定する。ソート条件は `sorts()` で別に指定する
- `query()`: Spring Data MongoDB の `Query` オブジェクトで指定する。ソート条件も `Query` 自体に含められる

`query()` を使う場合、次の2つの問題が起きます。

1. **`sorts()` を省略するとビルドに失敗する**: `Query` 側でソートを指定済みでも、`build()` が `IllegalArgumentException: sorts map is required.` をスローします。issue の例では Bean の生成に失敗し、アプリケーションが起動しません。
2. **`sorts()` を指定しても無視される**: ビルドは通りますが、読み取りには `Query` 側のソートだけが使われます。

```java
Query query = new Query()
        .with(Sort.by(Sort.Direction.ASC, "timestamp"))   // 実際に使われるソート
        .cursorBatchSize(10);

return new MongoCursorItemReaderBuilder<ReportData>()
        .name("reportReader")
        .template(mongoTemplate)
        .collection("reportData")
        .query(query)
        .sorts(Map.of("timestamp", Sort.Direction.DESC))  // 無視されるが、省略すると例外
        .targetType(ReportData.class)
        .build();
```

このコードは降順で読むようにも見えますが、実際は昇順です。必須チェックを通すためだけの `sorts()` がコードに残り、読み取り順を誤解しやすくなります。

## 原因

`MongoCursorItemReaderBuilder` の `build()` にある、`sorts` の必須チェックの条件が広すぎたことが原因です。

```java
Assert.state(StringUtils.hasText(this.jsonQuery) || this.query != null, "A query is required");

if (StringUtils.hasText(this.jsonQuery) || this.query != null) {
    Assert.notNull(this.sorts, "sorts map is required.");
}
```

直前の `Assert.state()` で「`jsonQuery` か `query` のどちらかがある」ことが保証されています。続く `if` も同じ条件なので常に真になり、どちらの指定方法でも `sorts` が必須になっていました。

一方 issue の説明によると、`query()` を使った場合は `MongoCursorItemReader` の `doOpen()`（ステップ開始時にリーダーを開き、検索を実行する内部メソッド）が渡された `Query` を使い、`createQuery()`（`jsonQuery` と `sorts` などから `Query` を組み立てる内部メソッド）を呼びません。`jsonQuery` が `null` のため、渡された `Query` がそのまま使われます。`sorts` の値はこの経路では参照されないため、必須にする意味がないチェックでした。

## 対応方針

修正内容は報告者の提案どおりです。[PR [#4922](https://github.com/spring-projects/spring-batch/issues/4922)](https://github.com/spring-projects/spring-batch/pull/4922) で、`MongoCursorItemReaderBuilder` の `build()` が次のように修正されました。

**1. 必須チェックの条件を限定**

`sorts` が必須になるのは、`jsonQuery` が指定され、かつ `query` が `null` の場合だけになりました。

```diff
-if (StringUtils.hasText(this.jsonQuery) || this.query != null) {
+if (StringUtils.hasText(this.jsonQuery) && this.query == null) {
     Assert.notNull(this.sorts, "sorts map is required.");
 }
```

**2. `sorts` が `null` のときは `setSort()` を呼ばない**

`sorts` を省略できるようになったことに合わせ、`sorts` が `null` でない場合だけ `reader.setSort(this.sorts)` を呼びます。

修正前後の `build()` の結果は次のとおりです。

| 指定内容 | 修正前 | 修正後 |
|---|---|---|
| `query` のみ、`sorts` なし | 例外 | **成功** |
| `query` のみ、`sorts` あり | 成功（`sorts` は無視される） | 成功（`sorts` は無視される） |
| `jsonQuery` のみ、`sorts` なし | 例外 | 例外 |
| `jsonQuery` のみ、`sorts` あり | 成功 | 成功 |

テストも2件追加され、`query` のみで `sorts` を省略しても例外が出ないことと、`jsonQuery` のみで `sorts` を省略すると `IllegalArgumentException` になることを確認しています。

**利用者への影響**

- 修正前のバージョンを使う場合、`query()` を使うときも `sorts()` の指定が必要です。値は無視されますが、誤解を防ぐため `Query` 側のソートと同じ内容にし、必須チェックを通すための指定だとコメントに残してください。
- `query()` を使う場合、ソートは `Query` 側に `with(Sort.by(...))` で指定します。修正版では、チェックを通すためだけに書いていた `sorts()` を削除できます。
- `query()` と `sorts()` を併用している既存コードは、`sorts()` の値が効いていません。意図した読み取り順が `Query` 側に書かれているか確認してください。`Query` 側にソートがなければ、`sorts()` に書いた順序では読み取られていません。必要な順序を `Query` の `with(Sort.by(...))` に移してください。修正後も、併用時に警告や例外は出ません。
- `jsonQuery()` を使う場合は、これまでどおり `sorts()` が必須です。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 5.2.2（報告環境。Spring Boot 3.5.0 と併用）。どのバージョンから存在したかは、issue と PR の記載からは特定できません。
- **バグが発生したコミット**: 不明（issue と PR に記載なし）

なお、この issue のマイルストーンは 6.1.0-M2 で、`for: backport-to-6.0.x` ラベル（6.0.x 系にも同じ修正を取り込む予定を示すラベル）が付いています。6.0.x と 5.2.x に修正が含まれるかどうかは、採用前にリリースノートで確認してください。
