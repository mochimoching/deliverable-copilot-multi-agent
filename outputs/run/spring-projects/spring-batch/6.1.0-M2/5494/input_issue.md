# Clarify SkipListener contract and reference docs about transaction scope

**Issue番号**: #5494
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-08-17
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5494

## 内容

This was initially discussed in #5436. The contract of `SkipListener` is incomplete, and the section [SkipListeners and Transactions](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/intercepting-execution.html#skipListenersAndTransactions) of the reference docs is misleading.

Other listeners like [ItemWriteListener#onWriteError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ItemWriteListener.html#onWriteError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk)) and [ChunkListener#onChunkError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ChunkListener.html#onChunkError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk)), explicitly mention that those methods are executed as part of the transaction driven by the step, **which is about to be rolled back**. As a result, any transactional operation that is called there should use a separate transaction. This is no different with the `SkipListener`: that listener is also called within each transaction when scanning a chunk, during which the specific transaction of the faulty item will be rolled back. Therefore, one should use a separate transaction in the skip listener (consistent behaviour with other listeners).

This issue is to clarify the API contract of the listener and update the reference docs accordingly.

cc @ctrung
