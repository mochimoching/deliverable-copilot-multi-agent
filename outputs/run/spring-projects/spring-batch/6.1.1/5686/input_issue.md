# Retry followed by skip does not recover when the retried write returns successfully on a rollback-only transaction

**Issue番号**: #5686
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-11-27
**ラベル**: type: bug, in: core, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5686

## 内容

This is a tricky issue which happens in very specific situations. In a fault-tolerant `ChunkOrientedStep` configured with both `retry` and `skip`, an exhausted retry is recovered by the skip policy: the chunk transaction is rolled back and the items of the chunk are re-attempted one by one, each in a fresh transaction (chunk scanning).

This does not happen when a retried write returns normally on a transaction that a previous attempt already marked rollback-only. The retry is then not exhausted, so the skip policy is never consulted. Since the fix of #5509, the step fails with `FatalStepExecutionException: Unable to process chunk`, caused by an internal `SilentlyRolledBackException`. Retry + skip would have recovered the same failure if the retried attempts had kept throwing.

The typical case is a JPA flush failure with Hibernate JDBC batching, as in #5509 and #5683:

1. Attempt 1: the flush throws an `OptimisticLockException`. The persistence provider marks the transaction rollback-only.
2. Attempt 2 (in-place retry, same transaction): with `hibernate.jdbc.batch_size` enabled, the flush does not throw, so the retry succeeds on a doomed transaction.
3. `writeChunk` detects the rollback-only transaction and throws a `SilentlyRolledBackException`, which is not a `RetryException`. The scan is therefore never entered, and the step fails.

Without JDBC batching, every in-place attempt keeps throwing, the retry is exhausted, and `retry` + `skip` completes the step. **The outcome depends on a persistence provider detail rather than on the configuration.**

## Environment

- Spring Batch 6.0.6 and 6.1.0
- Hibernate 7 with a `JpaTransactionManager`

## Steps to reproduce

The existing `testChunkFailsWhenInPlaceRetrySucceedsOnAnAlreadyDoomedTransaction` in `ChunkOrientedStepFaultToleranceJpaIntegrationTests` reproduces the failure with `retry(OptimisticLockException.class)` only. Adding a skip to the same step reproduces this issue:

```java
return new ChunkOrientedStepBuilder<Integer, Integer>(jobRepository, 10)
    .reader(new ListItemReader<>(List.of(1)))
    .writer(writer)
    .transactionManager(transactionManager)
    .faultTolerant()
    .retry(OptimisticLockException.class)
    .retryLimit(3)
    .skip(OptimisticLockException.class)
    .skipLimit(10)
    .build();
```

The writer reads the entity, updates it, and flushes. On its first invocation, a concurrent process bumps the version of the row between the read and the flush. A reproducer without JPA (H2): the first write attempt of a chunk fails with a retryable exception thrown through a joining transaction boundary (`TransactionTemplate` with `PROPAGATION_REQUIRED`), which marks the transaction rollback-only. Later attempts succeed.

## Expected behavior

The retried write completes on a doomed transaction, so the retry cannot succeed. It should be handled as an exhausted retry, with the exception of the failed attempt as its cause. Then:
- with a skip policy that accepts the exception, the chunk is scanned in new transactions, and the step completes (as it does when the retry is exhausted by exceptions);
- without a skip policy, the step still fails, with the original exception as the cause instead of a generic rollback-only error.

## Actual behavior

```
Step FAILED: read 1, write 0, skip 0, commit 0, rollback 1
Cause: FatalStepExecutionException: Unable to process chunk
       (the original OptimisticLockException is not part of the failure)
```

## Important notes

- A write that never failed but whose transaction was marked rollback-only, for example because a writer swallowed the exception of a joining transaction boundary, must keep failing the step as it does today. There is no failed attempt to hand to the skip policy.
- When fixed, the JPA scenario above should complete with the row updated and `rollback 1`. It should still fail without a skip policy, with the original cause.
- The behavior change affects only steps with retry + skip: the step goes from `FAILED` to recovered. It does not change how retry is handled, which stays in place by design (see #5683).
