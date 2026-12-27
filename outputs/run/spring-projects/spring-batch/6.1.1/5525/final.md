*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:00:54に生成されました。*

# @Nullable アノテーションの配置を Spring のコードスタイルに合わせる

## 課題概要

Spring Batch のソースコードで、`@Nullable` アノテーションを書く位置を Spring のコードスタイルに統一する改善です（[#5525](https://github.com/spring-projects/spring-batch/issues/5525)、ラベル: `type: enhancement`、マイルストーン: 6.1.1）。機能追加やバグ修正ではありません。

Spring Batch は、null 安全性のために JSpecify のアノテーションを使用しています。

> **補足: JSpecify と `@Nullable`**
> JSpecify は、Java の null 安全性を表す標準的なアノテーションを提供するライブラリです。`@Nullable` は「この値は `null` になり得る」ことを示し、IDE や静的解析ツールが `null` チェック漏れを検出する際の手がかりになります。
> JSpecify の `@Nullable` は、メソッドではなく型に付けるアノテーション（型アノテーション）です。そのため型の直前に書くと、どの型が `null` になり得るのかが読み取りやすくなります。今回の例では、修飾子の前に書いても戻り値の型に付く点は同じです。

推奨されるのは、`@Nullable` を対象の型の直前に置く書き方です。しかし、一部のコードはそうなっていませんでした。issue では次の3例が挙げられています。

| 対象（リンクは修正前のコード） | 修正前 | 推奨される配置 |
|---|---|---|
| [`BatchMetrics`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/observability/BatchMetrics.java#L56) | `@Nullable public static Duration` | `public static @Nullable Duration` |
| [`ChunkResponse`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-integration/src/main/java/org/springframework/batch/integration/chunk/ChunkResponse.java#L43) | `private @Nullable final String` | `private final @Nullable String` |
| [`JobRepository`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/repository/JobRepository.java#L105) | `@Nullable default JobInstance` | `default @Nullable JobInstance` |

推奨配置の参照先: [Spring Framework wiki の Code Style（Null-safety of APIs and fields）](https://github.com/spring-projects/spring-framework/wiki/Code-Style#null-safety-of-apis-and-fields)

## 原因

一部の `@Nullable` が、対象の型の直前という推奨位置に置かれていなかったためです。`public` や `default` などの修飾子の前に置く書き方と、`@Override` などと並べて独立した行に置く書き方が混在していました。

このような書き方が混在した経緯は、issue には書かれていません。

## 対応方針

[PR [#5526](https://github.com/spring-projects/spring-batch/issues/5526)](https://github.com/spring-projects/spring-batch/pull/5526) で、`@Nullable` を対象の型の直前へ移動しています。例えば `MapJobRegistry` の変更は次のとおりです。

```diff
-	@Nullable
 	@Override
-	public Job getJob(String name) {
+	public @Nullable Job getJob(String name) {
 		return this.map.get(name);
 	}
```

### 変更対象

diff で確認できる変更は、すべて `spring-batch-core` モジュールのものです。ただし、確認できたのは PR の diff の一部です。issue の3例のうち `BatchMetrics` と `JobRepository` は変更を確認できましたが、`spring-batch-integration` の `ChunkResponse` は未確認です。

メソッドの戻り値が中心ですが、`ChunkOrientedStep` の `pendingScanItems` のようなフィールドも含まれます。`JobRepository`、`JobExecution`、`StepExecution` など業務コードからよく使う API のほか、DAO、スコープ、チャンク処理の実装クラスやテストも対象です。

### 業務への影響

- 確認できた範囲では、この変更を理由に自分のバッチのコードや設定を直す必要はありません。変更は表記の統一だけで、メソッド名、引数、戻り値の型、処理内容は変わっていないためです。
- `null` を返し得るメソッドも変わりません。例えば `JobRepository` の `getLastJobExecution` は、該当する実行がなければ従来どおり `null` を返し得るため、呼び出し側の `null` チェックは引き続き必要です。
