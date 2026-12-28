# Document the transactional behavior of retry in chunk-oriented steps

**Issue番号**: #5683
**状態**: closed | **作成者**: danielzeliazkow | **作成日**: 2026-11-26
**ラベル**: in: documentation, type: enhancement, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5683

## 内容

Follow-up to #5509. Since 6.0.6 such a step fails instead of reporting COMPLETED, which fixes the silent data loss. The behaviour change behind it is still there, and it is not documented.

**What changed**

The same configuration behaves differently on the two engines. Example: `.faultTolerant().retry(OptimisticLockException.class).retryLimit(3)` with a `JpaTransactionManager`.

- **5.x, and the deprecated `chunk(int, PlatformTransactionManager)` builder:** a failed write rolls the chunk back and replays it in a **new** transaction. A transient conflict recovers.
- **`ChunkOrientedStep`:** the retry re-invokes the writer **in the same** chunk transaction.
  - After a JPA flush failure, that transaction is rollback-only. The same happens after any exception that crosses a joining `@Transactional` boundary.
  - So no retry attempt can ever commit, and the step fails.
  - The documented example, `DeadlockLoserDataAccessException`, has the same problem on most databases.

**Documentation**

- The 6.0 migration guide and "What's new" only say that retry is now based on Spring Framework 7 instead of Spring Retry.
- The [retry page](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html) says nothing about transactions.
- Only the [skip page](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/configuring-skip.html) explains that a scan re-attempts the items in fresh transactions, and that a failed JPA flush poisons the transaction.

**Workaround**

Declare such exceptions skippable instead of retryable. The scan then re-attempts each item in a new transaction. That gives one attempt per item instead of N.

**Request**

Either let retry roll back and re-attempt in a new transaction when the transaction is rollback-only (by default or as an opt-in), or at least document this on the retry page and in the migration guide.

**Environment:** Spring Batch 6.0.6, Spring Framework 7.0.11, Hibernate 7.

**Reproducer:** see #5509

## コメント

### コメント 1 by fmbenhassine (2026-11-27)

Thank you for the detailed report, @danielzeliazkow.

In 5.x, the retry feature was built on Spring Retry's stateful retry. A failed write rolled the chunk back and replayed it in a new transaction. In 6.x, retry is based on the core retry feature of Spring Framework 7, which is stateless. `ChunkOrientedStep` therefore re-invokes the writer inside the same chunk transaction. There is no plan to change this retry model for now.

You are right that this is not documented. I will update the documentation in the retry page and add a note to the migration guide to explain that:
- A retry re-invokes the writer in the same chunk transaction, so it only helps when the failure leaves that transaction usable
- A failure that marks the transaction rollback-only (for example a JPA flush failure, as in your case) or makes the database abort it cannot be recovered by an in-place retry. Configuring such exceptions as skippable is the way to go
- Exceptions thrown by writes must not be swallowed, so that the step can roll back and apply retry or skip

I will also update the outdated `DeadlockLoserDataAccessException` example on the retry page which cannot be retried in place on every database.

While investigating, I found one case where `retry` + `skip` does not recover as described: with Hibernate JDBC batching, the retried write returns without throwing on the doomed transaction, so the retry is never exhausted and the skip never engages. This is a bug and not a documentation matter, so I opened #5686 to track it.
