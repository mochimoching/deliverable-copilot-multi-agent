# Retrying a failed read of a paging item reader silently loses items

**Issue番号**: #5627
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-10-28
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/5627

## 内容

**Bug description**

The [Retry and `ItemReader`](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html#retryLogicAndReaders) section added for #5510 says that built-in paging readers such as `JdbcPagingItemReader` are safe to retry, because "the current position advances only once that query succeeds". When the page query fails, the retry silently loses items instead:

- If the first page query fails, the retried `read()` returns `null` and the step completes without reading anything. This happens with both `JdbcPagingItemReader` and `JpaPagingItemReader`.
- If a `JdbcPagingItemReader` page query fails after some of its rows were mapped (for example, the connection drops while rows are fetched), the retried `read()` continues after the last mapped row.
- `JpaPagingItemReader` leaves the transaction of the failed page open, so retrying the read of a later page fails with `IllegalStateException: Resource-local transaction already active` (also reported in #1665).

**Environment**

Spring Batch 6.0.0 to 6.0.6 and 6.1.0-RC1, Java 25, H2 and HSQLDB.

**Steps to reproduce**

The step of `ChunkOrientedStepReadRetryIllustrationTests`, with a `JdbcPagingItemReader` over a table of 10 rows:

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

The step ends `COMPLETED` with `readCount=0` and `writeCount=0`. If the second page query fails instead, all 10 items are written.

**Expected behavior**

A failed page query leaves the reader where it was, so the retried `read()` returns the same next item.

**Minimal Complete Reproducible example**

The tests of the PR I am about to open fail on `main`, for example with `expected: <[1, 2, 3, 4, 5]> but was: <[]>` for a failure of the first page query.


## コメント

### コメント 1 by beyondwin (2026-10-28)

PR: #5628
