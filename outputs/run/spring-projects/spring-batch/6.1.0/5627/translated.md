*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:01:52に生成されました）*

# ページングアイテムリーダーの失敗した読み込みをリトライすると、アイテムが警告なしに失われる

**Issue番号**: #5627
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-10-28
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/5627

## 内容

**バグの説明**

[#5510](https://github.com/spring-projects/spring-batch/issues/5510) で追加された [Retry and `ItemReader`](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html#retryLogicAndReaders) セクションには、`JdbcPagingItemReader` などの組み込みのページングリーダーは「現在位置はそのクエリが成功して初めて進む」ため、安全にリトライできると記載されています。しかし実際には、ページクエリが失敗すると、リトライによってアイテムが警告なしに失われます。

- 最初のページクエリが失敗した場合、リトライされた `read()` は `null` を返し、ステップは何も読み込まずに完了します。これは `JdbcPagingItemReader` と `JpaPagingItemReader` の両方で発生します。
- `JdbcPagingItemReader` のページクエリが、一部の行がマッピングされた後に失敗した場合(たとえば、行のフェッチ中に接続が切断された場合)、リトライされた `read()` は最後にマッピングされた行の次から続行します。
- `JpaPagingItemReader` は失敗したページのトランザクションを開いたままにするため、2ページ目以降の読み込みをリトライすると `IllegalStateException: Resource-local transaction already active` で失敗します(#1665 でも報告されています)。

**環境**

Spring Batch 6.0.0 から 6.0.6 および 6.1.0-RC1、Java 25、H2 および HSQLDB。

**再現手順**

`ChunkOrientedStepReadRetryIllustrationTests` のステップで、10行のテーブルに対して `JdbcPagingItemReader` を使用します。

```java
new ChunkOrientedStepBuilder<Integer, Integer>(jobRepository, 4)
    .reader(new JdbcPagingItemReaderBuilder<Integer>().name("reader")
        .dataSource(dataSource) // the first statement fails once with SQLTransientConnectionException
        .selectClause("select id")
        .fromClause("from source_item")
        .sortKeys(Map.of("id", Order.ASCENDING))
        .rowMapper((rs, rowNum) -> rs.getInt(1))
        .pageSize(4)
        .build())
    .writer(writer)
    .transactionManager(transactionManager)
    .faultTolerant()
    .retry(TransientDataAccessResourceException.class)
    .retryLimit(3)
    .build();
```

ステップは `readCount=0` および `writeCount=0` で `COMPLETED` として終了します。代わりに2番目のページクエリが失敗した場合は、10個のアイテムがすべて書き込まれます。

**期待される動作**

ページクエリが失敗してもリーダーは元の位置にとどまり、リトライされた `read()` は同じ次のアイテムを返します。

**最小限の完全な再現可能な例**

これから作成する PR のテストは `main` で失敗します。たとえば、最初のページクエリが失敗するケースでは `expected: <[1, 2, 3, 4, 5]> but was: <[]>` となります。


## コメント

### コメント 1 by beyondwin (2026-10-28)

PR: [#5628](https://github.com/spring-projects/spring-batch/issues/5628)
