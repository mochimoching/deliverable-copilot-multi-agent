*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:52:41に生成されました）*

# rollback-onlyのトランザクション上でリトライされた書き込みが正常に戻った場合、リトライ後のスキップによる回復が行われない

**Issue番号**: #5686
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-11-27
**ラベル**: type: bug, in: core, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5686

## 内容

これは、非常に特定の状況で発生する厄介な課題です。`retry`と`skip`の両方が設定されたフォールトトレラントな`ChunkOrientedStep`では、リトライが使い果たされると、スキップポリシーによって回復されます。つまり、チャンクのトランザクションがロールバックされ、チャンクのアイテムが1件ずつ、それぞれ新しいトランザクションで再試行されます（チャンクスキャン）。

以前の試行によってすでにrollback-onlyとマークされたトランザクション上で、リトライされた書き込みが正常に戻った場合、この回復は行われません。この場合、リトライは使い果たされていないため、スキップポリシーが参照されることはありません。[#5509](https://github.com/spring-projects/spring-batch/issues/5509) の修正以降、ステップは`FatalStepExecutionException: Unable to process chunk`で失敗し、その原因は内部的な`SilentlyRolledBackException`です。リトライされた試行が例外をスローし続けていれば、リトライ + スキップによって同じ失敗から回復できていたはずです。

典型的なケースは、[#5509](https://github.com/spring-projects/spring-batch/issues/5509) や [#5683](https://github.com/spring-projects/spring-batch/issues/5683) のような、HibernateのJDBCバッチ処理を使用した場合のJPAのフラッシュ失敗です。

1. 試行1: フラッシュが`OptimisticLockException`をスローします。永続化プロバイダーがトランザクションをrollback-onlyとしてマークします。
2. 試行2（その場でのリトライ、同一トランザクション）: `hibernate.jdbc.batch_size`が有効な場合、フラッシュは例外をスローしないため、失敗が確定しているトランザクション上でリトライが成功します。
3. `writeChunk`がrollback-onlyのトランザクションを検出し、`SilentlyRolledBackException`をスローしますが、これは`RetryException`ではありません。そのためスキャンに入ることはなく、ステップは失敗します。

JDBCバッチ処理を使用しない場合は、その場での試行がすべて例外をスローし続け、リトライが使い果たされ、`retry` + `skip`によってステップが完了します。**結果が、設定ではなく永続化プロバイダーの細部に依存しています。**

## 環境

- Spring Batch 6.0.6 および 6.1.0
- Hibernate 7（`JpaTransactionManager`を使用）

## 再現手順

`ChunkOrientedStepFaultToleranceJpaIntegrationTests`にある既存の`testChunkFailsWhenInPlaceRetrySucceedsOnAnAlreadyDoomedTransaction`は、`retry(OptimisticLockException.class)`のみでこの失敗を再現します。同じステップにスキップを追加すると、この課題が再現します。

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

ライターはエンティティを読み込み、更新し、フラッシュします。最初の呼び出し時に、読み込みとフラッシュの間で、並行プロセスが行のバージョンを上げます。JPAを使用しない再現方法（H2）: チャンクの最初の書き込み試行が、参加しているトランザクション境界（`PROPAGATION_REQUIRED`を指定した`TransactionTemplate`）を通じてスローされたリトライ可能な例外で失敗し、これによりトランザクションがrollback-onlyとしてマークされます。以降の試行は成功します。

## 期待される動作

リトライされた書き込みは失敗が確定しているトランザクション上で完了するため、リトライは成功し得ません。これは、失敗した試行の例外を原因とする、使い果たされたリトライとして扱われるべきです。その上で、次のようになります。
- 例外を受け入れるスキップポリシーがある場合、チャンクは新しいトランザクションでスキャンされ、ステップは完了します（例外によってリトライが使い果たされた場合と同様）。
- スキップポリシーがない場合、ステップは引き続き失敗しますが、汎用的なrollback-onlyエラーではなく、元の例外が原因となります。

## 実際の動作

```
Step FAILED: read 1, write 0, skip 0, commit 0, rollback 1
Cause: FatalStepExecutionException: Unable to process chunk
       (the original OptimisticLockException is not part of the failure)
```

## 重要な注意事項

- 一度も失敗していないものの、トランザクションがrollback-onlyとマークされた書き込み（たとえば、参加しているトランザクション境界の例外をライターが握りつぶした場合）は、現在と同様に、引き続きステップを失敗させなければなりません。スキップポリシーに渡すべき失敗した試行が存在しないためです。
- 修正後は、上記のJPAシナリオは、行が更新され、`rollback 1`となって完了するはずです。スキップポリシーがない場合は、引き続き元の原因とともに失敗するはずです。
- 動作の変更が影響するのは、リトライ + スキップを使用するステップのみです。ステップは`FAILED`から回復済みへと変わります。リトライの処理方法は変更されず、設計どおり、その場で行われるままです（[#5683](https://github.com/spring-projects/spring-batch/issues/5683) を参照）。
