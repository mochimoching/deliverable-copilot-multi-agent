# Document the behavior of ResourcelessTransactionManager regarding transaction synchronization

**Issue番号**: #5460
**状態**: closed | **作成者**: Youhoseong | **作成日**: 2026-07-13
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5460

## 内容

### Question / discussion

`ResourcelessTransactionManager` extends `AbstractPlatformTransactionManager` and does not override the synchronization setting, so it defaults to `SYNCHRONIZATION_ALWAYS`.

As a result, even though it manages no transactional resource, beginning a "transaction" still activates synchronization (`setActualTransactionActive(true)` + `initSynchronization()`). When a Step/Tasklet is configured with this transaction manager and performs JPA reads, `EntityManagerFactoryUtils` binds an `EntityManager` to the thread and reuses it for the whole scope.

### Why this is surprising

In a read-modify-write loop that re-queries the same entity, the shared bound `EntityManager` keeps returning the same managed instance from its first-level cache (a query does not overwrite an already-managed entity). If the writes are performed in a *separate* `@Transactional` (its own `EntityManager`) that commits to the DB, the shared read `EntityManager` never sees those commits — so every iteration re-reads the stale initial value and the last write wins (lost update).

Minimal shape:

```kotlin
// step tx manager = ResourcelessTransactionManager
for (id in ids) {
    val board = repo.findByKey(key)      // shared bound EM -> cached instance (e.g. 15)
    val next  = board.decrement()        // copy
    atomicTx.run { repo.save(next) }     // separate @Transactional/EM -> DB=14
}
// shared read EM still returns 15 next iteration -> all writes collapse to one
```

### The actual question

For a manager that is explicitly "resourceless", is `SYNCHRONIZATION_ALWAYS` intentional? Wouldn't `SYNCHRONIZATION_NEVER` be more appropriate, so that no resource (e.g. a JPA `EntityManager`) gets bound/reused for a transaction that manages nothing?

If this is considered pure misconfiguration (i.e. "use `JpaTransactionManager` when the tasklet touches JPA"), would a short Javadoc warning on `ResourcelessTransactionManager` about this JPA/EntityManager-binding footgun be acceptable?



## コメント

### コメント 1 by byeongdori (2026-07-13)

+1 — this matches what I've hit in practice, and the write-up captures the mechanism precisely.
The part that makes this a genuine footgun rather than plain user error is the name. ResourcelessTransactionManager reads as a promise that nothing gets bound to the thread, so it's entirely reasonable to assume a JPA read under it won't pin an EntityManager to TransactionSynchronizationManager. But because it inherits SYNCHRONIZATION_ALWAYS, doBegin still flips actualTransactionActive + initSynchronization(), and SharedEntityManagerCreator binds and reuses a single EM for the whole scope. From there the stale first-level-cache / lost-update behavior is completely silent — the worst failure mode.
That said, I don't think flipping the default to SYNCHRONIZATION_NEVER is obviously safe. ALWAYS is presumably there so that TransactionSynchronization callbacks still fire for code — including parts of Batch itself — that registers them without a backing resource. NEVER would quietly drop those callbacks, trading a somewhat-visible JPA gotcha for a subtler "my afterCommit never ran" one.
So the Javadoc-warning route seems like the right cost/benefit: keep the behavior, but document that under SYNCHRONIZATION_ALWAYS a JPA read will bind and reuse an EntityManager for the scope, and steer people toward a resource-aware manager (JpaTransactionManager) when the tasklet actually touches JPA. Happy to help word that note if it's useful.

### コメント 2 by cfcromn (2026-07-13)

Hi, I’d be interested in contributing a Javadoc clarification if the current synchronization behavior is considered intentional.

Once the expected guidance is confirmed, I could add a focused warning explaining that transaction synchronization may still cause resources such as a JPA EntityManager to be bound to the thread, and that a resource-aware transaction manager should be used when a step accesses JPA.

### コメント 3 by fmbenhassine (2026-11-25)

Thanks for the detailed write-up. `SYNCHRONIZATION_ALWAYS` is needed by Spring Batch itself, so we won't change it. `ResourcelessTransactionManager` is the default transaction manager of steps, and `TaskletStep`, `TransactionAwareBufferedWriter` (`FlatFileItemWriter`) and others register transaction synchronizations. With `SYNCHRONIZATION_NEVER`, I checked that a `TaskletStep` fails with `Transaction synchronization is not active`, and a `FlatFileItemWriter` keeps the lines of a chunk that was rolled back.

The stale read comes from how a JPA `EntityManager` is scoped, not from this manager. Using a `JpaTransactionManager` instead yields the same staleness: your loop reads the same cached value, as long as the write is committed in a separate transaction. So switching the transaction manager does not fix it. Either do the read and the write in the same transaction (the same `EntityManager` then sees the update), or, if the write has to stay in a separate transaction, read in its own short transaction (or clear/refresh the persistence context) so that each read starts from a fresh `EntityManager`.

`ResourcelessTransactionManager` has no Javadoc today, so a PR that documents this is welcome: it manages no resource and rolls nothing back, it keeps synchronization active on purpose, and resources bound to that scope (like an `EntityManager`) live for the whole chunk or tasklet.
