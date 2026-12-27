# Step completes when afterChunk or afterWrite leaves the chunk transaction rollback-only

**Issue番号**: #5665
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-11-14
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5665

## 内容

**Bug description**

Since #5509, a chunk whose transaction is rollback-only after the write fails the step instead of being counted as written. That check runs before `ItemWriteListener#afterWrite` and `ChunkListener#afterChunk`, which are both called inside the chunk transaction. If one of them leaves the transaction rollback-only and returns normally, the chunk is rolled back, and the step completes with no failure and without counting the items as skipped.

A listener can do this without throwing: for example, `afterChunk` saves an audit row with a Spring Data JPA repository, whose methods are transactional by default, the save fails, and the listener catches the exception. The `ItemWriteListener` Javadoc recommends not doing transactional work there, and `REQUIRES_NEW` avoids the problem. This issue is not about making that usage work, but about the step failing instead of completing when it happens, as it does when the listener throws. A step built with the deprecated `chunk(int, PlatformTransactionManager)` already fails with `UnexpectedRollbackException` when `afterWrite` does this.

With items 1, 2, 3, 4 and a chunk size of 2, and the listener doing this on the first chunk only:

- 6.0.6 and 6.1.0-RC1: `COMPLETED`, rows 3 and 4, read count 4, write count 4, commit count 2, rollback count 0.
- main `899ccc33e`: `COMPLETED`, rows 3 and 4, read count 4, write count 2, commit count 1, rollback count 1.

The same happens with `afterWrite`, with a step that is not fault tolerant, with a concurrent step (`afterWrite`), and on the middle or last chunk. When a chunk is scanned after a skippable write failure, a listener that does this on a scanned item drops that item.

If the step fails instead, writes that were committed outside the chunk transaction (for example by a writer using `REQUIRES_NEW`) are repeated on restart. That is already what happens when the listener throws.

**Environment**

Spring Batch 6.0.6, 6.1.0-RC1, and main `899ccc33e`. Java 25. H2.

**Steps to reproduce**

A chunk-oriented step of size 2 over 1, 2, 3, 4 that inserts each item into a table, with this listener:

```java
.listener(new ChunkListener<Integer, Integer>() {
	@Override
	public void afterChunk(Chunk<Integer> chunk) {
		if (chunk.getItems().contains(1)) {
			try {
				new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
					throw new IllegalStateException("audit failed");
				});
			}
			catch (IllegalStateException ex) {
				// the listener handles its own error
			}
		}
	}
})
```

**Expected behavior**

The step fails. A restart writes 1, 2, 3, and 4.

**Minimal Complete Reproducible example**

`ChunkOrientedStepListenerRollbackOnlyIntegrationTests` in the pull request.


## コメント

### コメント 1 by beyondwin (2026-11-14)

PR: #5666
