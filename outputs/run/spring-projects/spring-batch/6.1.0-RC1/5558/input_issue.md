# Restart after a failure during chunk scanning skips the remaining items of the chunk in ChunkOrientedStep

**Issue番号**: #5558
**状態**: closed | **作成者**: pius712 | **作成日**: 2026-09-26
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5558

## 内容

**Bug description**

When a `ChunkOrientedStep` fails while scanning a chunk (for example because the skip limit is exceeded on one of the scanned items), restarting the job does not process the items of that chunk that were not written before the failure. The restarted step reads nothing from that chunk and completes successfully, so those items are silently lost.

While a chunk is scanned, each item is re-attempted in its own transaction. Each of those transactions that commits calls `ItemStream#update` on the reader, but the reader has already read the whole chunk at that point, so the saved reader state is the position *after the last item of the chunk*, while only the items before the failing one are committed.

In Spring Batch 5, `FaultTolerantStepBuilder` registered reader streams in a `ChunkMonitor`, which did not update the reader state while a chunk was being scanned and saved an offset instead (`ChunkMonitor.OFFSET`). On restart, the reader was positioned at the start of the chunk and the already scanned items were read and discarded, so the job resumed right after them. `ChunkOrientedStep` has no equivalent, which makes this a regression for jobs migrated from `FaultTolerantStepBuilder`.

The commit for #5493 states that "a failure while scanning fails the step, so the job remains restartable", but in practice the restart does not resume where the scan stopped.

**Environment**

- Spring Batch 6.0.5, and `main` as of c15bfcea7
- Java 25, H2

**Steps to reproduce**

A single chunk of 5 items, a restartable reader (any reader that saves its state, e.g. `FlatFileItemReader`, `JdbcCursorItemReader`, or any `AbstractItemCountingItemStreamItemReader`), a writer that fails on items `2` and `4` with a skippable exception, and `skipLimit(1)`:

```java
new ChunkOrientedStepBuilder<String, String>(jobRepository, 5)
	.reader(restartableReader) // items 1, 2, 3, 4, 5
	.writer(chunk -> {
		for (String item : chunk) {
			if (faultyItems.contains(item)) { // "2" and "4"
				throw new IllegalStateException("Simulated write error for item: " + item);
			}
			jdbcTemplate.update("INSERT INTO delivery (item_number) VALUES (?)", item);
		}
	})
	.transactionManager(transactionManager)
	.faultTolerant()
	.skip(IllegalStateException.class)
	.skipLimit(1)
	.build();
```

1. Run the job: the write of the chunk fails, the chunk is scanned: `1` is written, `2` is skipped, `3` is written, `4` exceeds the skip limit and the step FAILS. Items `1` and `3` are committed. The saved reader state (`read.count`) is `5`.
2. Fix the data (`faultyItems.clear()`) and restart the job.

A complete test case is available in the linked pull request (`ChunkOrientedStepScanModeRestartIntegrationTests`).

**Expected behavior**

The restart resumes after item `3`: items `4` and `5` are written, and the job completes with `1, 3, 4, 5` written. This is what Spring Batch 5.2.4 does with the equivalent `FaultTolerantStepBuilder` configuration.

**Actual behavior**

The restarted step reads no items (`readCount=0`) and completes with status `COMPLETED`. Items `4` and `5` are never written, and nothing indicates that they were lost.


## コメント

### コメント 1 by fmbenhassine (2026-09-29)

This is a valid issue, thank you for raising it!

I tested with v5 and indeed the behaviour is different. However, the following is inaccurate:

> the job completes with 1, 3, 4, 5 written. This is what Spring Batch 5.2.4 does

With v5, the output is 1, 3, 3, 4, 5. There is a duplicate write for item 3. `ChunkMonitor.incrementOffset()` is only reached when the scanned item's write succeeds, so skipping 2 never advances the offset: it ends at 2 instead of 3, the restart replays two reads and writes 3 twice. 

So relative to v5 this is a regression from duplication to silent data loss, and we should fix the offset semantics rather than restoring them (the offset should count read positions instead of committed items). PR #5559 seems to go in the right direction for that.

I will plan the fix for the next release.
