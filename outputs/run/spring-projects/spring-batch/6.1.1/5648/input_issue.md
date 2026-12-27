# Restart after a retried page query resumes at the wrong item

**Issue番号**: #5648
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-11-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5648

## 内容

**Bug description**

A fault-tolerant chunk step that retries a failed page query and commits that chunk restarts at the wrong item. The job then completes with rows written twice or not at all. The [Retry and `ItemReader`](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html#retryLogicAndReaders) section says the position of a paging reader advances only once the query succeeds.

With `JdbcPagingItemReader`, page size 4 and 10 rows, the query of the second page times out once, the retry succeeds, and a later write fails:

- Chunk size 4, write of item 9 fails: the restart writes 6, 7, 8, 9, 10. Items 6 to 8 were already committed.
- Chunk size 3, write of item 7 fails: the restart writes 8, 9, 10. Item 7 is never written.

I ran this on real databases with 6.0.6, 6.1.0-RC1 and main, and got these results with:

- MySQL 8.4 and one `DataSource`: `max_execution_time` exceeded (`UncategorizedSQLException`) or `lock_wait_timeout` exceeded (`CannotAcquireLockException`).
- PostgreSQL 16 and the reader on its own `DataSource`: `statement_timeout` exceeded (`QueryTimeoutException`).

Some failures are not affected. With PostgreSQL and one `DataSource`, the failed statement aborts the chunk transaction. The killed connection of a reader on its own `DataSource` stays bound to the chunk transaction, so the retry fails too. In both cases the step fails with the correct count, and its restart resumes at the right item.

Other readers:

- `RepositoryItemReader` (6.0.6, 6.1.0-RC1) and `PageableItemReader` (6.1.0-RC1), with 8 rows and chunk and page size 4: the first page query fails once and the write of item 5 fails. The restart writes 6, 7, 8 and completes without item 5. `MongoPagingItemReader` shares this code, and I only checked it with the mocks of the shared restart test. This needs a source whose failure does not mark the chunk transaction rollback-only. A Spring Data JPA repository on the step's transaction manager fails the step with `SilentlyRolledBackException`, and its restart is correct.
- `JpaPagingItemReader`, since the fix of #5627 (`002cd7402` on main, `f929edcac` on `6.0.x`, not released): with 10 rows, the query of the second page fails once and the write of item 9 fails. The restart completes without item 9. Before that fix, the retry failed with `Resource-local transaction already active`.
- `JdbcPagingItemReader`, since the same fix, on H2 with chunk size 4: if the first page query fails once and the next chunk fails before the second page is committed, the restart fails with `Parameter "#1" is not set` on `WHERE ((id > ?))`. Before that fix, the job completed with no items (#5627).
- `maxItemCount` also counts the failed attempt: on main, with `maxItemCount(4)` and one failed page query, the job completes after 3 items.

Not covered here: a read that is skipped before a chunk scan still counts towards the scan offset (`ChunkOrientedStep`), so the restart of that scan can lose an item. This happens with and without this change, and I can report it separately.

**Environment**

Spring Batch 6.0.6, 6.1.0-RC1, main `84bc35860` (MySQL 8.4, PostgreSQL 16, H2) and `6.0.x` `19613797f` (H2). Java 25.

**Steps to reproduce**

```java
new ChunkOrientedStepBuilder<Integer, Integer>(jobRepository, 3)
    .reader(new JdbcPagingItemReaderBuilder<Integer>().name("reader")
        .dataSource(dataSource) // MySQL, the DataSource of the transaction manager, max_execution_time=1000
        .selectClause("select id")
        .fromClause("from source_item")
        .sortKeys(Map.of("id", Order.ASCENDING))
        .rowMapper((rs, rowNum) -> rs.getInt(1))
        .pageSize(4)
        .build())
    .writer(writer) // fails once on item 7
    .transactionManager(transactionManager)
    .faultTolerant()
    .retryPolicy(RetryPolicy.builder()
        .maxRetries(1)
        .delay(Duration.ofMillis(2500))
        .includes(DataAccessException.class)
        .build())
    .build();
```

In the `afterCommit` callback of the first chunk, another session runs `LOCK TABLES source_item WRITE`, and the callback waits until the lock is held. The session keeps the lock for 2 seconds, so the query of the second page exceeds `max_execution_time` once.

Run the job, then restart the failed execution. The first run commits items 1 to 6 with `reader.read.count=7`, one more than the items read.

**Expected behavior**

The restart continues with the first item that was not written, and `read.count` does not include the failed page query.

**Minimal Complete Reproducible example**

`ChunkOrientedStepPagingReaderRetryTests#restartAfterRetriedPageReadResumesWithTheFirstUnwrittenItem` in the pull request. It fails the page from the row mapper, like the existing test in that class, so it applies to main and `6.0.x`. The releases need a failing statement as in the step above.


## コメント

### コメント 1 by beyondwin (2026-11-05)

Pull request: #5649
