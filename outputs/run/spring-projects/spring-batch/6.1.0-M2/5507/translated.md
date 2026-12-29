# ジョブの並列実行時にMongoSequenceIncrementerでTransientTransactionErrorが発生する

**Issue番号**: #5507
**状態**: closed | **作成者**: bcaillard | **作成日**: 2026-08-30
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5507

## 内容

**バグの説明**
課題 [#4960](https://github.com/spring-projects/spring-batch/issues/4960) は完全には解決されていません。デフォルト設定で複数のバッチインスタンスを並列に実行すると、シーケンスのインクリメント時にトランザクションエラーが必ず発生するようになりました。

```
Caused by: com.mongodb.MongoCommandException: Command execution failed on MongoDB server with error 251 (NoSuchTransaction): 'Transaction with { txnNumber: 2 } has been aborted.' on server xxx:27017. The full response is {""errorLabels"": [""TransientTransactionError""], ""ok"": 0.0, ""errmsg"": ""Transaction with { txnNumber: 2 } has been aborted."", ""code"": 251, ""codeName"": ""NoSuchTransaction"", ""$clusterTime"": {""clusterTime"": {""$timestamp"": {""t"": 1787842933, ""i"": 1}}, ""signature"": {""hash"": {""$binary"": {""base64"": ""9IjGm+ZQOCuAm/GkrrAqLJ9be9M="", ""subType"": ""00""}}, ""keyId"": 7641827476305346561}}, ""operationTime"": {""$timestamp"": {""t"": 1787842933, ""i"": 1}}}
  at com.mongodb.internal.connection.ProtocolHelper.getCommandFailureException(ProtocolHelper.java:210)
  at com.mongodb.internal.connection.InternalStreamConnection.receiveCommandMessageResponse(InternalStreamConnection.java:570)
  at com.mongodb.internal.connection.InternalStreamConnection.sendAndReceiveInternal(InternalStreamConnection.java:494)
  at com.mongodb.internal.connection.InternalStreamConnection.lambda$sendAndReceive$1(InternalStreamConnection.java:383)
  at com.mongodb.internal.connection.InternalStreamConnection.sendAndReceive(InternalStreamConnection.java:386)
  at com.mongodb.internal.connection.UsageTrackingInternalConnection.sendAndReceive(UsageTrackingInternalConnection.java:111)
  at com.mongodb.internal.connection.DefaultConnectionPool$PooledConnection.sendAndReceive(DefaultConnectionPool.java:757)
  at com.mongodb.internal.connection.CommandProtocolImpl.execute(CommandProtocolImpl.java:60)
  at com.mongodb.internal.connection.DefaultServer$DefaultServerProtocolExecutor.execute(DefaultServer.java:207)
  at com.mongodb.internal.connection.DefaultServerConnection.executeProtocol(DefaultServerConnection.java:112)
  at com.mongodb.internal.connection.DefaultServerConnection.command(DefaultServerConnection.java:82)
  at com.mongodb.internal.connection.DefaultServerConnection.command(DefaultServerConnection.java:74)
  at com.mongodb.internal.connection.DefaultServer$OperationCountTrackingConnection.command(DefaultServer.java:297)
  at com.mongodb.internal.operation.SyncOperationHelper.lambda$executeRetryableWrite$11(SyncOperationHelper.java:285)
  at com.mongodb.internal.operation.SyncOperationHelper.lambda$withSourceAndConnection$1(SyncOperationHelper.java:146)
  at com.mongodb.internal.operation.SyncOperationHelper.withSuppliedResource(SyncOperationHelper.java:177)
  at com.mongodb.internal.operation.SyncOperationHelper.lambda$withSourceAndConnection$2(SyncOperationHelper.java:142)
  at com.mongodb.internal.operation.SyncOperationHelper.withSuppliedResource(SyncOperationHelper.java:177)
  at com.mongodb.internal.operation.SyncOperationHelper.withSourceAndConnection(SyncOperationHelper.java:138)
  at com.mongodb.internal.operation.SyncOperationHelper.lambda$executeRetryableWrite$12(SyncOperationHelper.java:270)
  at com.mongodb.internal.operation.SyncOperationHelper.lambda$decorateWriteWithRetries$13(SyncOperationHelper.java:329)
  at com.mongodb.internal.async.function.RetryingSyncSupplier.get(RetryingSyncSupplier.java:67)
  at com.mongodb.internal.operation.SyncOperationHelper.executeRetryableWrite(SyncOperationHelper.java:297)
  at com.mongodb.internal.operation.BaseFindAndModifyOperation.execute(BaseFindAndModifyOperation.java:81)
  at com.mongodb.client.internal.MongoClusterImpl$OperationExecutorImpl.execute(MongoClusterImpl.java:472)
  at com.mongodb.client.internal.MongoCollectionImpl.executeFindOneAndUpdate(MongoCollectionImpl.java:787)
  at com.mongodb.client.internal.MongoCollectionImpl.findOneAndUpdate(MongoCollectionImpl.java:780)
  at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:104)
  at java.base/java.lang.reflect.Method.invoke(Method.java:565)
  at org.springframework.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:281)
  at org.springframework.data.mongodb.SessionAwareMethodInterceptor.invoke(SessionAwareMethodInterceptor.java:130)
  at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
  at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:222)
  at jdk.proxy2/jdk.proxy2.$Proxy144.findOneAndUpdate(Unknown Source)
  at org.springframework.batch.core.repository.dao.mongodb.MongoSequenceIncrementer.lambda$nextLongValue$1(MongoSequenceIncrementer.java:67)
  at org.springframework.data.mongodb.core.MongoTemplate.execute(MongoTemplate.java:632)
```

この操作はデフォルトでアトミックであるため、`MongoSequenceIncrementer`はトランザクション内で実行されるべきではないように思われます（私が何か誤解しているのでなければ）。

一時的な回避策として、`ResourcelessTransactionManager`を使用せざるを得ない状況です。しかし、新しい実装では、`MongoDefaultBatchConfiguration`が`DefaultBatchConfiguration`を通じて`MongoTransactionManager`の使用を強制するため、これはもはや簡単ではありません：

```
ObjectProvider<MongoTransactionManager> transactionManager,
@BatchTransactionManager ObjectProvider<MongoTransactionManager> batchTransactionManager,
```

そのため、`@BatchTransactionManager`修飾子を付けた`ResourcelessTransactionManager` Beanを宣言することができません。

さらに、`BatchDataMongoAutoConfiguration`の`SpringBootBatchMongoConfiguration`を継承し、単純に`getTransactionManager()`をオーバーライドできることを期待しています。

現状では、`SpringBootBatchMongoConfiguration`および`MongoDefaultBatchConfiguration`と同様のコードを複製し、`DefaultBatchConfiguration`を継承したうえで、独自の自動設定において、`@AutoConfiguration(before = BatchDataMongoAutoConfiguration.class)`とあわせて`@EnableConfigurationProperties(BatchDataMongoProperties.class)`で`BatchDataMongoProperties`を有効にする必要があります。

おそらく、2つの独立した自動設定があるべきではないでしょうか：

- `BatchDataMongoProperties`を有効にするためのもの
- MongoDBのバッチインフラストラクチャ設定（`JobRepository`、`JobOperator`など）のためのもの

ただ、これは別のスレッドで扱うべきかもしれません。


**環境**

- Spring Batch Core 6.0.4
- Spring Boot Batch 4.1.0
- Testcontainers MongoDB 2.0.5（mongodb/mongodb-community-server:8.0.4-ubuntu2204、**ReplicaSet**を使用）

**再現手順**
[#4960](https://github.com/spring-projects/spring-batch/issues/4960) と同じです。

**期待される動作**
[#4960](https://github.com/spring-projects/spring-batch/issues/4960) と同じです。


## コメント

### コメント 1 by quaff (2026-08-31)

> この操作はデフォルトでアトミックであるため、`MongoSequenceIncrementer`はトランザクション内で実行されるべきではないように思われます（私が何か誤解しているのでなければ）。

同意します。

### コメント 2 by fmbenhassine (2026-09-02)

この妥当な課題を報告いただきありがとうございます。

https://github.com/spring-projects/spring-batch/issues/4960#issuecomment-3546075290 に取り組んでいた際に遭遇した意外な事実を調査するため、さらに深く掘り下げたところ、2つのスレッドのトランザクションが同じカウンタードキュメントで競合した場合、MongoDBはその1つのステートメントについて一時的な書き込み競合を報告するだけでなく、サーバー側でトランザクション全体をアボートすることがわかりました（`NoSuchTransaction`）。いったんそうなると、そのセッションは使い物にならなくなります。同じtxnNumber/セッションで送信される後続のコマンドは、すべて同じように`NoSuchTransaction`で失敗します。`nextLongValue()`内で`findOneAndUpdate`の呼び出しをリトライしても、すでに見込みのない同じセッションでコマンドを再送するだけであり、そこにはリトライで乗り越えられる「一時的」なものは何も残っていません。`createJobInstance()`のトランザクション全体を_新しい_セッションで最初からリトライする必要がありますが、これはインクリメンター自身のローカルな`RetryTemplate`が到達できる範囲とは異なるスコープです。

> この操作はデフォルトでアトミックであるため、`MongoSequenceIncrementer`はトランザクション内で実行されるべきではないように思われます（私が何か誤解しているのでなければ）。

それは理にかなっています。Spring Frameworkにもこれと似た仕組みがあります。`MySQLMaxValueIncrementer`には`setUseNewConnection(boolean)`という設定があり、デフォルトはtrueで、そのJavadocには次のように書かれています：

```
true is necessary to support transactional storage engines, using an isolated separate transaction for the increment operation.
```

同じ考え方をMongoのインクリメンターにも適用できます。私はDBの専門家ではありませんが、実際のDBのSEQUENCEオブジェクトは決してロールバックしないと思います（シーケンスジェネレーターは、欠番が生じることも含めて非トランザクションであることが期待されており、これは標準的な慣行のようです）。`createJobInstance()`を囲むトランザクションが後で無関係な理由により失敗した場合、シーケンス値はロールバックされず、その値は単に消費されてスキップされます。これはシーケンスジェネレーターの標準的な動作として受け入れられているものであり（JDBCのシーケンスと同様）、リグレッションにはなりません。

MySQLのインクリメンターとの唯一の違いは次のとおりです。MongoDBでは、単一ドキュメントに対する`findOneAndUpdate`は、マルチステートメントトランザクション内で実行されるかどうかにかかわらずアトミックであるため、それを独自のトランザクションでラップする必要はありません。ラップしても正確性の面では何も得られず、むしろ並行時の競合を積極的に悪化させます（ドキュメント単位で完結する競合を、トランザクション全体のアボートに変えてしまいます）。したがって、インクリメンターの呼び出し中は進行中のトランザクションを一時停止することを提案します。それで十分です。

修正は次のリリースに予定しました。

---

> ただ、これは別のスレッドで扱うべきかもしれません。

はい、それは別の議論です。#5508 がその解決に向けて正しい方向に進んでいるようです。

### コメント 3 by krewetka (2026-09-03)

こんにちは。私たちも、Spring Batch 6に切り替えて以来、no such transactionエラーの問題がはるかに頻繁に発生するようになっています。

2つの並列ジョブが実行されているときに確実に発生し、かなりの頻度で、どのステップ上でもないところで発生します。ジョブ上で発生します（つまりステップの作成時です）。

スタックトレース：
`
org.springframework.batch.core.job.JobExecutionException: Flow execution ended unexpectedly
	at org.springframework.batch.core.job.flow.FlowJob.doExecute(FlowJob.java:141)
	at org.springframework.batch.core.job.AbstractJob.execute(AbstractJob.java:293)
	at org.springframework.batch.core.launch.support.TaskExecutorJobLauncher$1.run(TaskExecutorJobLauncher.java:220)
	at org.springframework.core.task.SyncTaskExecutor.execute(SyncTaskExecutor.java:88)
	at org.springframework.batch.core.launch.support.TaskExecutorJobLauncher.launchJobExecution(TaskExecutorJobLauncher.java:211)
	at org.springframework.batch.core.launch.support.TaskExecutorJobLauncher.run(TaskExecutorJobLauncher.java:109)
	at org.springframework.batch.core.launch.support.SimpleJobOperator.start(SimpleJobOperator.java:201)
	at org.springframework.batch.core.launch.support.TaskExecutorJobOperator.start(TaskExecutorJobOperator.java:117)
	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(Unknown Source)
	at java.base/java.lang.reflect.Method.invoke(Unknown Source)
	at org.springframework.aop.support.AopUtils.invokeJoinpointUsingReflection(AopUtils.java:359)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.invokeJoinpoint(ReflectiveMethodInvocation.java:190)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:158)
	at org.springframework.transaction.interceptor.TransactionInterceptor$1.proceedWithInvocation(TransactionInterceptor.java:133)
	at org.springframework.transaction.interceptor.TransactionAspectSupport.invokeWithinTransaction(TransactionAspectSupport.java:371)
	at org.springframework.transaction.interceptor.TransactionInterceptor.invoke(TransactionInterceptor.java:130)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
	at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:222)
	at jdk.proxy2/jdk.proxy2.$Proxy165.start(Unknown Source)
	at com.musement.relevance.batch.RunJobTasklet.lambda$runJobInNewThread$0(RunJobTasklet.java:59)
	at java.base/java.lang.Thread.run(Unknown Source)
Caused by: org.springframework.batch.core.job.flow.FlowExecutionException: Ended flow=flow_relevance_venue_market_20260903 at state=flow_relevance_venue_market_20260903.step5 with exception
	at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:176)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.start(SimpleFlow.java:141)
	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(Unknown Source)
	at java.base/java.lang.reflect.Method.invoke(Unknown Source)
	at org.springframework.aop.support.AopUtils.invokeJoinpointUsingReflection(AopUtils.java:359)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.invokeJoinpoint(ReflectiveMethodInvocation.java:190)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:158)
	at org.springframework.aop.support.DelegatingIntroductionInterceptor.doProceed(DelegatingIntroductionInterceptor.java:134)
	at org.springframework.aop.support.DelegatingIntroductionInterceptor.invoke(DelegatingIntroductionInterceptor.java:122)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
	at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:222)
	at jdk.proxy2/jdk.proxy2.$Proxy125.start(Unknown Source)
	at org.springframework.batch.core.job.flow.FlowJob.doExecute(FlowJob.java:135)
	... 20 more
Caused by: org.springframework.data.mongodb.TransientClientSessionException: Command execution failed on MongoDB server with error 251 (NoSuchTransaction): 'Transaction with { txnNumber: 1826 } has been aborted.' on server pl-0-eu-west-1.80nhs.mongodb.net:1040. The full response is {"errorLabels": ["TransientTransactionError"], "ok": 0.0, "errmsg": "Transaction with { txnNumber: 1826 } has been aborted.", "code": 251, "codeName": "NoSuchTransaction", "$clusterTime": {"clusterTime": {"$timestamp": {"t": 1788434488, "i": 12}}, "signature": {"hash": {"$binary": {"base64": "W//BzHS/rdJIuukCjrEEit9dnwM=", "subType": "00"}}, "keyId": 7624538815599738882}}, "operationTime": {"$timestamp": {"t": 1788434488, "i": 12}}}
	at org.springframework.data.mongodb.core.MongoExceptionTranslator.doTranslateException(MongoExceptionTranslator.java:143)
	at org.springframework.data.mongodb.core.MongoExceptionTranslator.translateExceptionIfPossible(MongoExceptionTranslator.java:72)
	at org.springframework.data.mongodb.core.MongoTemplate.potentiallyConvertRuntimeException(MongoTemplate.java:3170)
	at org.springframework.data.mongodb.core.MongoTemplate.execute(MongoTemplate.java:628)
	at org.springframework.batch.core.repository.dao.mongodb.MongoSequenceIncrementer.lambda$nextLongValue$0(MongoSequenceIncrementer.java:66)
	at org.springframework.core.retry.RetryTemplate.execute(RetryTemplate.java:174)
	at org.springframework.batch.core.repository.dao.mongodb.MongoSequenceIncrementer.nextLongValue(MongoSequenceIncrementer.java:66)
	at org.springframework.batch.core.repository.dao.mongodb.MongoStepExecutionDao.createStepExecution(MongoStepExecutionDao.java:74)
	at org.springframework.batch.core.repository.support.SimpleJobRepository.createStepExecution(SimpleJobRepository.java:131)
	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(Unknown Source)
	at java.base/java.lang.reflect.Method.invoke(Unknown Source)
	at org.springframework.aop.support.AopUtils.invokeJoinpointUsingReflection(AopUtils.java:359)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.invokeJoinpoint(ReflectiveMethodInvocation.java:190)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:158)
	at org.springframework.transaction.interceptor.TransactionInterceptor$1.proceedWithInvocation(TransactionInterceptor.java:133)
	at org.springframework.transaction.interceptor.TransactionAspectSupport.invokeWithinTransaction(TransactionAspectSupport.java:371)
	at org.springframework.transaction.interceptor.TransactionInterceptor.invoke(TransactionInterceptor.java:130)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
	at org.springframework.batch.core.repository.support.AbstractJobRepositoryFactoryBean.lambda$getObject$0(AbstractJobRepositoryFactoryBean.java:212)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
	at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:222)
	at jdk.proxy2/jdk.proxy2.$Proxy164.createStepExecution(Unknown Source)
	at org.springframework.batch.core.job.SimpleStepHandler.handleStep(SimpleStepHandler.java:111)
	at org.springframework.batch.core.job.flow.JobFlowExecutor.executeStep(JobFlowExecutor.java:70)
	at org.springframework.batch.core.job.flow.support.state.StepState.handle(StepState.java:68)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:166)
	... 32 more
Caused by: com.mongodb.MongoCommandException: Command execution failed on MongoDB server with error 251 (NoSuchTransaction): 'Transaction with { txnNumber: 1826 } has been aborted.' on server pl-0-eu-west-1.80nhs.mongodb.net:1040. The full response is {"errorLabels": ["TransientTransactionError"], "ok": 0.0, "errmsg": "Transaction with { txnNumber: 1826 } has been aborted.", "code": 251, "codeName": "NoSuchTransaction", "$clusterTime": {"clusterTime": {"$timestamp": {"t": 1788434488, "i": 12}}, "signature": {"hash": {"$binary": {"base64": "W//BzHS/rdJIuukCjrEEit9dnwM=", "subType": "00"}}, "keyId": 7624538815599738882}}, "operationTime": {"$timestamp": {"t": 1788434488, "i": 12}}}
	at com.mongodb.internal.connection.ProtocolHelper.getCommandFailureException(ProtocolHelper.java:210)
	at com.mongodb.internal.connection.InternalStreamConnection.receiveCommandMessageResponse(InternalStreamConnection.java:520)
	at com.mongodb.internal.connection.InternalStreamConnection.sendAndReceiveInternal(InternalStreamConnection.java:448)
	at com.mongodb.internal.connection.InternalStreamConnection.lambda$sendAndReceive$0(InternalStreamConnection.java:375)
	at com.mongodb.internal.connection.InternalStreamConnection.sendAndReceive(InternalStreamConnection.java:378)
	at com.mongodb.internal.connection.UsageTrackingInternalConnection.sendAndReceive(UsageTrackingInternalConnection.java:111)
	at com.mongodb.internal.connection.DefaultConnectionPool$PooledConnection.sendAndReceive(DefaultConnectionPool.java:757)
	at com.mongodb.internal.connection.CommandProtocolImpl.execute(CommandProtocolImpl.java:60)
	at com.mongodb.internal.connection.DefaultServer$DefaultServerProtocolExecutor.execute(DefaultServer.java:207)
	at com.mongodb.internal.connection.DefaultServerConnection.executeProtocol(DefaultServerConnection.java:112)
	at com.mongodb.internal.connection.DefaultServerConnection.command(DefaultServerConnection.java:82)
	at com.mongodb.internal.connection.DefaultServerConnection.command(DefaultServerConnection.java:74)
	at com.mongodb.internal.connection.DefaultServer$OperationCountTrackingConnection.command(DefaultServer.java:297)
	at com.mongodb.internal.operation.SyncOperationHelper.lambda$executeRetryableWrite$10(SyncOperationHelper.java:267)
	at com.mongodb.internal.operation.SyncOperationHelper.lambda$withSourceAndConnection$0(SyncOperationHelper.java:131)
	at com.mongodb.internal.operation.SyncOperationHelper.withSuppliedResource(SyncOperationHelper.java:156)
	at com.mongodb.internal.operation.SyncOperationHelper.lambda$withSourceAndConnection$1(SyncOperationHelper.java:130)
	at com.mongodb.internal.operation.SyncOperationHelper.withSuppliedResource(SyncOperationHelper.java:156)
	at com.mongodb.internal.operation.SyncOperationHelper.withSourceAndConnection(SyncOperationHelper.java:129)
	at com.mongodb.internal.operation.SyncOperationHelper.lambda$executeRetryableWrite$11(SyncOperationHelper.java:252)
	at com.mongodb.internal.operation.SyncOperationHelper.lambda$decorateWriteWithRetries$12(SyncOperationHelper.java:308)
	at com.mongodb.internal.async.function.RetryingSyncSupplier.get(RetryingSyncSupplier.java:67)
	at com.mongodb.internal.operation.SyncOperationHelper.executeRetryableWrite(SyncOperationHelper.java:279)
	at com.mongodb.internal.operation.BaseFindAndModifyOperation.execute(BaseFindAndModifyOperation.java:80)
	at com.mongodb.client.internal.MongoClusterImpl$OperationExecutorImpl.execute(MongoClusterImpl.java:448)
	at com.mongodb.client.internal.MongoCollectionImpl.executeFindOneAndUpdate(MongoCollectionImpl.java:787)
	at com.mongodb.client.internal.MongoCollectionImpl.findOneAndUpdate(MongoCollectionImpl.java:780)
	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(Unknown Source)
	at java.base/java.lang.reflect.Method.invoke(Unknown Source)
	at org.springframework.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:281)
	at org.springframework.data.mongodb.SessionAwareMethodInterceptor.invoke(SessionAwareMethodInterceptor.java:118)
	at org.springframework.aop.framework.ReflectiveMethodInvocation.proceed(ReflectiveMethodInvocation.java:179)
	at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:222)
	at jdk.proxy2/jdk.proxy2.$Proxy199.findOneAndUpdate(Unknown Source)
	at org.springframework.batch.core.repository.dao.mongodb.MongoSequenceIncrementer.lambda$nextLongValue$1(MongoSequenceIncrementer.java:67)
	at org.springframework.data.mongodb.core.MongoTemplate.execute(MongoTemplate.java:626)
	... 54 more
`

同じ問題のようです。

このコミットで修正されているかもしれないことを確認しました。そのリリースはどこで期待できますか？

現在、私たちの本番ソリューションで深刻な問題を引き起こしています。

### コメント 4 by fmbenhassine (2026-09-04)

@krewetka 

> そのリリースはどこで期待できますか？

修正は、今後リリースされるv6.0.6と、それに続くv6.1.0で利用可能になります。リリース日はまだ決まっていませんが、最新情報は[Springリリースカレンダー](https://spring.io/projects#release-calendar)で確認できます。
