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

ビルド時の検証と実行時の動作の食い違いを図にすると、次のとおりです（`doOpen()` 以降は issue の説明に基づきます）。

```plantuml
@startuml
title 修正前: query() を指定した場合の流れ
participant "利用者のコード" as User
participant "MongoCursorItemReaderBuilder" as Builder
participant "MongoCursorItemReader" as Reader

User -> Builder : query(query) を指定
User -> Builder : build()
alt sorts() を省略
  Builder --> User : IllegalArgumentException\n(sorts map is required.)
else sorts() を指定
  Builder -> Reader : setSort(sorts)
  Builder --> User : MongoCursorItemReader
  ...ステップ実行時...
  Reader -> Reader : doOpen()
  note right of Reader
    jsonQuery が null のため、渡された Query を使用。
    createQuery() は呼ばれず、sorts は無視される
  end note
end
@enduml
```

## 原因

`MongoCursorItemReaderBuilder` の `build()` にある、`sorts` の必須チェックの条件が広すぎたことが原因です。

```java
Assert.state(StringUtils.hasText(this.jsonQuery) || this.query != null, "A query is required");

if (StringUtils.hasText(this.jsonQuery) || this.query != null) {
    Assert.notNull(this.sorts, "sorts map is required.");
}
```

直前の `Assert.state()` で「`jsonQuery` か `query` のどちらかがある」ことが保証されています。続く `if` も同じ条件なので常に真になり、どちらの指定方法でも `sorts` が必須になっていました。

一方 issue の説明によると、`query()` を使った場合は `MongoCursorItemReader` の `doOpen()` が渡された `Query` を使い、`createQuery()` を呼びません。`sorts` の値はこの経路では参照されないため、必須にする意味がないチェックでした。

## 対応方針

[PR #4922](https://github.com/spring-projects/spring-batch/pull/4922) で、`MongoCursorItemReaderBuilder` の `build()` が次のように修正されました。

**1. 必須チェックの条件を限定**

`sorts` が必須になるのは、`jsonQuery` が指定され、かつ `query` が `null` の場合だけになりました。

```diff
-if (StringUtils.hasText(this.jsonQuery) || this.query != null) {
+if (StringUtils.hasText(this.jsonQuery) && this.query == null) {
     Assert.notNull(this.sorts, "sorts map is required.");
 }
```

**2. `setSort()` の呼び出しに null ガードを追加**

`sorts` を省略できるようになったことに合わせ、`sorts` が `null` でない場合だけ `reader.setSort(this.sorts)` を呼びます。

修正前後の `build()` の結果は次のとおりです。

| 指定内容 | 修正前 | 修正後 |
|---|---|---|
| `query` のみ、`sorts` なし | 例外 | **成功** |
| `query` のみ、`sorts` あり | 成功（`sorts` は無視される） | 成功（無視される動作を変える変更は diff にない） |
| `jsonQuery` のみ、`sorts` なし | 例外 | 例外 |
| `jsonQuery` のみ、`sorts` あり | 成功 | 成功 |

テストも2件追加され、`query` のみで `sorts` を省略しても例外が出ないことと、`jsonQuery` のみで `sorts` を省略すると `IllegalArgumentException` になることを確認しています。

**利用者への影響**

- `query()` を使う場合、ソートは `Query` 側に `with(Sort.by(...))` で指定します。修正版では、チェックを通すためだけに書いていた `sorts()` を削除できます。
- `query()` と `sorts()` を併用している既存コードは、`sorts()` の値が効いていません。意図した読み取り順が `Query` 側に書かれているか確認してください。
- `jsonQuery()` を使う場合は、これまでどおり `sorts()` が必須です。

**issue 本文と diff の整合性**

「`sorts` の検証は `jsonQuery` を使う場合にのみ必要」という報告者の提案と修正内容は一致しており、齟齬は見当たりません。ただし、`query()` と `sorts()` を併用したときに警告や例外を出す変更は含まれていないため、`sorts()` が無視されることには修正後も気づきにくいと考えられます。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 5.2.2（報告環境。Spring Boot 3.5.0 と併用）。どのバージョンから存在したかは、入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報に記載がなく、特定できません（そのためリンクも記載していません）。

なお、修正側の情報として、この issue のマイルストーンは 6.1.0-M2 で、`for: backport-to-6.0.x` ラベルが付いています。6.0.x での具体的な修正バージョンや、5.2.x に修正が適用されるかどうかは、入力情報からは確認できません。
