## 課題概要

Spring Batch のソースコードで、`@Nullable` アノテーションを書く位置を Spring のコードスタイルに統一する改善です（[#5525](https://github.com/spring-projects/spring-batch/issues/5525)、ラベル: `type: enhancement`、マイルストーン: 6.1.1）。機能追加やバグ修正ではありません。

Spring Batch は、null 安全性のために JSpecify のアノテーションを使用しています。

> **補足: JSpecify と `@Nullable`**
> JSpecify は、Java の null 安全性を表す標準的なアノテーションを提供するライブラリです。`@Nullable` は「この値は `null` になり得る」ことを示し、IDE や静的解析ツールが `null` チェック漏れを検出する際の手がかりになります。

推奨されるのは、`@Nullable` を対象の型の直前に置く書き方です。しかし、一部のコードはそうなっていませんでした。issue では次の3例が挙げられています。

| 対象（リンクは修正前のコード） | 修正前 | 推奨される配置 |
|---|---|---|
| [`BatchMetrics`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/observability/BatchMetrics.java#L56) | `@Nullable public static Duration` | `public static @Nullable Duration` |
| [`ChunkResponse`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-integration/src/main/java/org/springframework/batch/integration/chunk/ChunkResponse.java#L43) | `private @Nullable final String` | `private final @Nullable String` |
| [`JobRepository`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/repository/JobRepository.java#L105) | `@Nullable default JobInstance` | `default @Nullable JobInstance` |

推奨配置の参照先: [Spring Framework wiki の Code Style（Null-safety of APIs and fields）](https://github.com/spring-projects/spring-framework/wiki/Code-Style#null-safety-of-apis-and-fields)

## 原因

一部の `@Nullable` が、対象の型の直前という推奨位置に置かれていなかったためです。diff で確認できる修正前の書き方は、主に次の2種類です。

| 修正前の書き方 | 例 |
|---|---|
| `public` や `default` などの修飾子の前に置く | `@Nullable public Throwable getExitException()`（`ExitStatus`） |
| `@Override` などと並べて独立した行に置く | `@Nullable`（改行）`@Override`（改行）`public Job getJob(String name)`（`MapJobRegistry`） |

このような書き方が混在した経緯は、issue には書かれていません。

## 対応方針

[PR #5526](https://github.com/spring-projects/spring-batch/pull/5526) で、`@Nullable` を対象の型の直前へ移動しています。例えば `MapJobRegistry` の変更は次のとおりです。

```diff
-	@Nullable
 	@Override
-	public Job getJob(String name) {
+	public @Nullable Job getJob(String name) {
 		return this.map.get(name);
 	}
```

### 変更対象

diff で確認できる変更は、すべて `spring-batch-core` モジュールのものです。メソッドの戻り値が中心ですが、`ChunkOrientedStep` の `pendingScanItems` のようなフィールドも含まれます。

| 分類 | 主なクラス・インターフェース |
|---|---|
| リポジトリ・参照 API | `JobRepository`、`JobExplorer`、`SimpleJobRepository`、`ResourcelessJobRepository`、`SimpleJobExplorer`、`AbstractJobRepositoryFactoryBean` |
| DAO | `JobInstanceDao`、`StepExecutionDao`、`JdbcJobExecutionDao`、`JdbcJobInstanceDao`、`JdbcStepExecutionDao`、`MongoStepExecutionDao` |
| 実行情報 | `JobExecution`、`StepExecution`、`ExitStatus` |
| 登録・起動 | `MapJobRegistry`、`MapStepRegistry`、`SimpleJobOperator` |
| スコープ | `BatchScopeSupport`、`JobScope`、`StepScope` |
| チャンク処理 | `ChunkOrientedStep`、`ChunkOrientedTasklet`、`SimpleChunkProvider` |
| メトリクス | `BatchMetrics` |
| テスト | `TaskletStepExceptionTests` |

このほか、著作権表記の終了年の `present` への変更、`@author` の追加、長くなったシグネチャの改行も一部のファイルで行われています。

### 業務への影響

- 確認できる範囲の変更は表記の統一だけで、メソッド名、引数、戻り値の型、処理内容に変更は見当たりません。そのため、既存のバッチ処理の動作に影響する可能性は低いと推測されます。ただし、issue には互換性についての記載がありません。
- `null` を返し得るメソッドも変わりません。例えば `JobRepository` の `getLastJobExecution` は、該当する実行がなければ従来どおり `null` を返し得るため、呼び出し側の `null` チェックは引き続き必要です。

### issue 本文と diff の照合

`@Nullable` を型の直前へ移すという方針は、issue と diff で一致しています。ただし、入力の diff は50,000文字で切り詰められ、`TaskletStepExceptionTests` の途中で終わっています。そのため、PR 全体の変更範囲は確認できていません。

| issue の例 | diff での確認結果 |
|---|---|
| `BatchMetrics` | 推奨配置への変更を確認 |
| `JobRepository` | 推奨配置への変更を確認 |
| `ChunkResponse`（`spring-batch-integration`） | 確認できる範囲には含まれない。切り詰められた部分で変更されているかどうかは不明 |
