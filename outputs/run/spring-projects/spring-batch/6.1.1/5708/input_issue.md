# MongoItemWriter documentation does not describe its transactional behavior with a MongoTransactionManager

**Issue番号**: #5708
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-12-10
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5708

## 内容

The Javadoc of `MongoItemWriter` says:

> Since MongoDB is not a transactional store, a best effort is made to persist written data at the last moment, yet still honor job status contracts. No attempt to roll back is made if an error occurs during writing.

This is no longer accurate since MongoDB 4.0, which supports multi-document transactions on replica sets (4.2 for sharded clusters). When the step uses a `MongoTransactionManager`, the writes of `MongoItemWriter` are part of the chunk transaction and are rolled back with it. The statement is still true with any other transaction manager, including the default `ResourcelessTransactionManager`.

The Javadoc also does not mention that, when a transaction is active, the items are buffered and written in a `beforeCommit` synchronization. As a consequence, write errors are thrown at commit time, outside the call to the writer, so the skip and retry policies of the step do not apply to them.

The reference documentation has a related inaccuracy: the item writers table in the appendix says that items are written "through the `MongoOperations.save(Object)` method", while the writer uses bulk operations (`insert`, `replaceOne` with upsert, or `remove`, depending on the mode).
