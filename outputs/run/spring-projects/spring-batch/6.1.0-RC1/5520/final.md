*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました。*

## 課題概要

`FlatFileItemReaderBuilder` で `comments(String...)` を呼んだ後に `addComment(String)` を呼ぶと、`UnsupportedOperationException` がスローされるバグです（[#5520](https://github.com/spring-projects/spring-batch/issues/5520)）。issue では、この 2 つは併用できるはずの API として報告されています。

再現コード（issue より）:

```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
    .resource(resource)
    .comments("@")
    .addComment("+")   // AbstractList.add で UnsupportedOperationException
    ...
```

`comments(...)` だけなら動き、`comments(...)` の後に `addComment(...)` を呼ぶと例外になります。そのため、両者を併用している設定は、Reader の Bean を生成するときに `UnsupportedOperationException` で失敗します。

## 原因

`comments(String...)` が `Arrays.asList(comments)` の固定サイズリストをそのままフィールドに保持していたためです。`Arrays.asList` のリストは要素の置き換えはできますが、`add` / `remove` は例外になります。issue によると、後続の `addComment(String)` がそのリストに `List.add` を呼ぶため、`UnsupportedOperationException` になります。

## 対応方針

PR [#5523](https://github.com/spring-projects/spring-batch/pull/5523) で修正されています。

**本体の変更**（`FlatFileItemReaderBuilder.java`、1 行）:

```java
// 修正前
this.comments = Arrays.asList(comments);
// 修正後
this.comments = new ArrayList<>(Arrays.asList(comments));
```

修正で `comments(...)` が変更可能な `ArrayList` を保持するようになり、後から `addComment(...)` で追加できるようになります。

**テストの追加**（`FlatFileItemReaderBuilderTests.java`）:
- `comments("@")` の後に `addComment("+")` を呼んでも、両方のコメント行が読み飛ばされることを確認するテスト `testAddCommentAfterComments` を追加しました。

## バグの発生タイミング

- **バージョン**: issue によると、6.0.x（`main`）と 5.x に存在します。5.x のどのバージョンから発生したかは記載がありません。マイルストーンは 6.1.0-RC1 です。ラベルには `for: backport-to-6.0.x` が付いています。
- **コミット**: 確認時点のコミットは [`cb69762`](https://github.com/spring-projects/spring-batch/commit/cb69762) で、混入コミットは不明です。
