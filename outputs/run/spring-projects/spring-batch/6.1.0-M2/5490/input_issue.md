# `ChunkOrientedStep` does not re-invoke the `ItemProcessor` during chunk scanning, unlike `FaultTolerantChunkProcessor`

**Issue番号**: #5490
**状態**: closed | **作成者**: se-meiser | **作成日**: 2026-08-11
**ラベル**: type: bug, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5490

## 内容

**Bug description**

In Spring Batch 6.0.4, the deprecated `TaskletStep` code path and the new `ChunkOrientedStep` code path diverge during skip scanning: `TaskletStep` re-invokes the `ItemProcessor`, while `ChunkOrientedStep` reuses the previously cached processor output.

When the processor creates a JPA entity, this causes `ChunkOrientedStep` to write a stale entity after the initial write has failed and the transaction has rolled back. The stale entity produces a different exception, so
`SkipListener#onSkipInWrite` receives a downstream Hibernate exception rather than the business exception that caused the item to be skipped.

Both implementations ship in 6.0.4. The linked reproducer executes both jobs in one application with identical
reader, processor, writer, entity, chunk size, and skip configuration; only the step-builder API differs.

**Environment**

- Spring Batch: 6.0.4
- Java: 17
- Spring Framework / Spring Boot: 7.0.8 / 4.1.0
- JPA provider: Hibernate ORM 7.4.1.Final
- Database: H2
- Build tool: Maven

**Steps to reproduce**

1. Define a JPA entity with a generated id and `@Version` field. Its `@PrePersist` callback throws a `BusinessValidationException` for an invalid entity.
2. Configure an `ItemProcessor` that creates this entity for each input item.
3. Configure an `ItemWriter` that calls `EntityManager.persist` and `flush`, and a fault-tolerant step that skips `BusinessValidationException`.
4. Run the same valid / invalid / valid input through a step built with the deprecated API:

   ```java
   new StepBuilder("taskletStep", jobRepository)
           .chunk(1, transactionManager)
           .reader(reader()).processor(processor()).writer(writer())
           .faultTolerant()
           .skip(BusinessValidationException.class).skipLimit(10)
           .listener(recordingSkipListener)
           .build();
   ```

5. Run the same input through a step built with the new API:

   ```java
   new StepBuilder("chunkOrientedStep", jobRepository)
           .chunk(1)
           .transactionManager(transactionManager)
           .reader(reader()).processor(processor()).writer(writer())
           .faultTolerant()
           .skip(BusinessValidationException.class).skipLimit(10)
           .listener(recordingSkipListener)
           .build();
   ```

6. Compare the throwable received by `SkipListener#onSkipInWrite` and the processor invocation count.

**Expected behavior**

The two step implementations should preserve the same scan-mode behaviour within the same Spring Batch version.
For the invalid item, `SkipListener#onSkipInWrite` should receive the original `BusinessValidationException`, and the processor-created entity used for scan mode should be fresh rather than mutated by the failed write.

**Minimal Complete Reproducible example**

https://github.com/se-meiser/spring-batch-scan-mode-reproducer


---

### Additional analysis

#### Observed result

The deprecated `TaskletStep` path delivers `BusinessValidationException` to the skip listener. The `ChunkOrientedStep` path delivers:

```text
org.hibernate.PropertyValueException: Detached entity with generated id '...' has an uninitialized version value
```

The reproducer also shows that the processor is invoked again during the deprecated-path scan but not during the `ChunkOrientedStep` scan.

#### Mechanism

1. The processor creates a JPA entity.
2. The writer calls `persist` and `flush`. Hibernate assigns the generated id to the Java entity instance before its `@PrePersist` callback throws the business exception.
3. The chunk transaction rolls back, but rollback does not unassign the id from that Java instance; it has a non-null id and null `@Version`.
4. `ChunkOrientedStep#writeChunk` stores the processed output with `chunkTracker.enterScanMode(chunk)`.
5. In the following transaction, `ChunkOrientedStep#scan` directly calls `itemWriter.write(singleItemChunk)` on the cached output. Hibernate therefore detects a stale/detached entity and throws `PropertyValueException`.
6. That scan-mode exception is passed to `SkipListener#onSkipInWrite`, hiding the original validation failure.

The previous `FaultTolerantChunkProcessor#transform` reprocessed the input unless `processorTransactional` was false:

```java
O cached = (cacheIterator != null && cacheIterator.hasNext()) ? cacheIterator.next() : null;
if (cached != null && !processorTransactional) {
    output = cached;
} else {
    output = doProcess(item);
}
```

`processorTransactional` defaulted to `true`. `ChunkOrientedStepBuilder` in 6.0.4 has no corresponding option.

#### Related issues already fixed

This is distinct from the following fixes already included in 6.0.4:

- #5210 — transaction rollback / persistence-context cleanup before scanning. The stale state here is on the Java object retained as the processed output; clearing the persistence context cannot restore it.
- #5377 — JPA skip handling that resulted in `UnexpectedRollbackException`. Here the item is skipped, but its reported reason is wrong.

Related context: #3950 stated the rewrite goal as "minimal changes to the current behaviour". The Spring Batch 6 migration guide documents the builder syntax change but does not describe this scan-mode behaviour change or a replacement for `processorTransactional`.

#### Impact

Any processor that produces an output mutated by a failed write can report a misleading skip reason. JPA entities are a clear example, but the changed requirement is broader: processed outputs must now be safely re-writable after a failed transaction rather than merely being re-processable.

#### Possible directions

1. Re-invoke the `ItemProcessor` for scanned items, restoring the old default behaviour.
2. Reintroduce an explicit `processorTransactional`-equivalent option on `ChunkOrientedStepBuilder`.
3. If cached-output reuse is intentional, document this migration behaviour and consider preserving the original write exception for `SkipListener#onSkipInWrite`; it is available at `ChunkOrientedStep#writeChunk` when `onWriteError` is invoked.

Happy to submit a PR if you indicate the preferred direction.


## コメント

### コメント 1 by fmbenhassine (2026-08-25)

This is a valid issue. Thank you for reporting it and for providing an example!

I will restore the old default behaviour of re-invoking the `ItemProcessor` for scanned items and reintroduce the `processorTransactional` flag in the new implementation.
