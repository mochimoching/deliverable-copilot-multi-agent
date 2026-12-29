# TransientTransactionError in MongoSequenceIncrementer during parallel job executions

**Issue番号**: #5507
**状態**: closed | **作成者**: bcaillard | **作成日**: 2026-08-30
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5507

## 内容

**Bug description**
Issue [#4960](https://github.com/spring-projects/spring-batch/issues/4960) is not fully resolved. When running multiple batch instances in parallel with the default configuration, a transaction error is now consistently raised when incrementing a sequence.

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

It seems that `MongoSequenceIncrementer` should not execute within a transaction, since the operation is atomic by default (unless I am misunderstanding something).

As a temporary workaround, I am forced to use `ResourcelessTransactionManager`. However, with the new implementation, this is no longer straightforward because `MongoDefaultBatchConfiguration` enforces the use of `MongoTransactionManager` through `DefaultBatchConfiguration` :

```
ObjectProvider<MongoTransactionManager> transactionManager,
@BatchTransactionManager ObjectProvider<MongoTransactionManager> batchTransactionManager,
```

Therefore, I cannot declare a `ResourcelessTransactionManager` bean with the `@BatchTransactionManager` qualifier.

In addition, I would expect to be able to extend `SpringBootBatchMongoConfiguration` from `BatchDataMongoAutoConfiguration` and simply override `getTransactionManager()`.

Currently, I have to duplicate code similar to `SpringBootBatchMongoConfiguration` and `MongoDefaultBatchConfiguration`, extend `DefaultBatchConfiguration`, and, in my own auto-configuration, enable `BatchDataMongoProperties` with `@EnableConfigurationProperties(BatchDataMongoProperties.class)` together with `@AutoConfiguration(before = BatchDataMongoAutoConfiguration.class)`.

Perhaps there should be two separate auto-configurations:

- one to enable BatchDataMongoProperties;
- one for MongoDB batch infrastructure configuration (JobRepository, JobOperator, etc.).

But maybe that deserves its own thread.


**Environment**

- Spring Batch Core 6.0.4
- Spring Boot Batch 4.1.0
- Testcontainers MongoDB 2.0.5 (mongodb/mongodb-community-server:8.0.4-ubuntu2204 with **ReplicaSet**)

**Steps to reproduce**
Same as [#4960](https://github.com/spring-projects/spring-batch/issues/4960).

**Expected behavior**
Same as [#4960](https://github.com/spring-projects/spring-batch/issues/4960).


## コメント

### コメント 1 by quaff (2026-08-31)

> It seems that `MongoSequenceIncrementer` should not execute within a transaction, since the operation is atomic by default (unless I am misunderstanding something).

I agree.

### コメント 2 by fmbenhassine (2026-09-02)

Thank you for reporting this valid issue.

After digging deeper to investigate the surprising facts I encountered when working on https://github.com/spring-projects/spring-batch/issues/4960#issuecomment-3546075290, it turns out that when two threads' transactions race on the same counter document, MongoDB doesn't just report a transient write conflict on that one statement, but it aborts the entire transaction server-side (`NoSuchTransaction`). Once that happens, the session is dead: every subsequent command sent on that same txnNumber/session fails identically with `NoSuchTransaction`. Retrying the `findOneAndUpdate` call inside `nextLongValue()` just resends the command on the same doomed session, where there's nothing "transient" left to retry past. The whole `createJobInstance()` transaction would need to be retried from scratch in a _new_ session, which is a different scope than the incrementer's own local RetryTemplate can reach.

> It seems that `MongoSequenceIncrementer` should not execute within a transaction, since the operation is atomic by default (unless I am misunderstanding something).

That makes sense. There's a similar arrangement of this in Spring Framework:  `MySQLMaxValueIncrementer` has a setting `setUseNewConnection(boolean)` which defaults to true, whose Javadoc says:

```
true is necessary to support transactional storage engines, using an isolated separate transaction for the increment operation.
```

We can apply the same idea to the Mongo incrementer as well. I am not a DB expert, but I think that real DB SEQUENCE objects never roll back (sequence generators are expected to be non-transactional, gaps included, which seems to be a standard practice). If the enclosing transaction of `createJobInstance()` later fails for an unrelated reason, the sequence value won't roll back and the value is just consumed and skipped. That's the accepted standard behavior for sequence generators (similar to JDBC sequences), and would not be a regression.

The only difference compared to the MySQL incrementer is the following: since a single-document `findOneAndUpdate` is atomic in MongoDB regardless of whether it runs inside a multi-statement transaction or not, it is not necessary to wrap it in its own transaction. This adds nothing correctness-wise and actively makes concurrent contention worse (turns a self-contained per-document conflict into a whole-transaction abort). Therefore, I would suggest to suspend the ongoing transaction during the call to the incrementer, which is enough.

I planned the fix for the next release.

---

> But maybe that deserves its own thread.

Yes, that's a different discussion. #5508 seems to go in the right direction to solve it.

### コメント 3 by krewetka (2026-09-03)

Hello, we are also having much more often issues with no such transaction error since we switched to spring batch 6.

It does happen for sure when two parallel jobs are running and quite often it does not happen on any of the steps. It does happen on job ( so when creating steps).

Stack trace:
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

Seems it is the same problem.

I saw it might be fixed in this commit. Where could we expect release of it?

It causes serious issues on our production solution right now.

### コメント 4 by fmbenhassine (2026-09-04)

@krewetka 

> Where could we expect release of it?

The fix will be available in the upcoming v6.0.6 and the following v6.1.0. The release date is not set yet, but you can follow the [Spring release calendar](https://spring.io/projects#release-calendar) for any updates.
