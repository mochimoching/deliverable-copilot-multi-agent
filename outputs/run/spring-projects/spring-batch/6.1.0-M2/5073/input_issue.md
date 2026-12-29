# Add flushing support in RepositoryItemWriter

**Issue番号**: #5073
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2025-11-02
**ラベル**: in: infrastructure, type: enhancement, related-to: item-readers-writers
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5073

## 内容


### Discussed in https://github.com/spring-projects/spring-batch/discussions/5034

<div type='discussions-op-text'>

<sup>Originally posted by **Walnussbaer** October 17, 2025</sup>
Simple question: why is there even a `RepositoryItemWriter` based on `CrudRepository`?

It does not make sense to me, because `CrudRepository` does not provide the `saveAllAndFlush` method. 

So to me this ItemWriter is not compatible with the rollback logic of Spring Batch. How shall Spring Batch know when to rollback if the flush is happening outside of the actual step? If something goes wrong flushing the data to the database, the writer has already returned, so Spring Batch cannot rollback the transaction and repeat the chunk. 

Is this intended behaviour and do I get something wrong? 

Any helpful answer is appreciated.

Also, https://docs.spring.io/spring-batch/docs/4.3.8/reference/html/readersAndWriters.html#itemWriter states the following:

_After writing out the list, any flushing that may be necessary can be performed before returning from the write method. For example, if writing to a Hibernate DAO, multiple calls to write can be made, one for each item. The writer can then call flush on the hibernate session before returning._</div>

## コメント

### コメント 1 by fmbenhassine (2025-11-02)

The flush is done during the commit, and indeed, if the commit fails, an OLFE is thrown and the state is corrupted (there is an old known issue for this, see #1826, which I attempted to fix many years ago https://github.com/spring-projects/spring-batch/pull/591#issuecomment-805046582, but I gave up because the current implementation of the chunk-oriented step was not straightforward to update, see #3950 ).

Like the documentation mentions, the recommendation is to perform the flush in the writer (see https://github.com/spring-projects/spring-batch/issues/1826#issuecomment-566286912 as well). For example, the `JpaItemWriter` [does that](https://github.com/spring-projects/spring-batch/blob/4fd95415a2392be12e095e00da3aae606a6709fe/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/database/JpaItemWriter.java#L107), and so should the `RepositoryItemWriter`. So your concern is valid and I think we need to update it to use an interface that has a `saveAllAndFlush` method, like `org.springframework.data.jpa.repository.JpaRepository#saveAllAndFlush(Iterable<S> entities)`.

### コメント 2 by DragonFSKY (2026-06-24)

Thanks for confirming the issue. If no one is already working on this, I’d be happy to help.

My first instinct would be to keep the existing `CrudRepository` contract, since `RepositoryItemWriter` is not JPA-specific today. Would you prefer that compatibility to be preserved, or should this move to an interface such as `JpaRepository`?

One other question: for a configured `methodName`, should flushing stay with that method, or should the writer try to flush afterwards?

Once the direction is clear, I’d be happy to work on it.

### コメント 3 by fmbenhassine (2026-09-11)

Resolved by keeping `RepositoryItemWriter` on `CrudRepository` (not narrowing to `JpaRepository`) and adding two ways to flush items:

1. `setMethodName` now supports whole-chunk methods, not just per-item ones. If the named method accepts a single `Iterable` argument (e.g. `JpaRepository#saveAllAndFlush(Iterable)`), it's invoked once with the whole chunk instead of once per item. So JPA users can now write `writer.setMethodName("saveAllAndFlush")` without subclassing.
2. For repositories where `save` and `flush` are separate operations, a new protected `flush()` hook (no-op by default) is called after the chunk is written. Subclasses can override it to flush the repository. The repository field is now protected to support this.
