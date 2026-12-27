# Multi-threaded worker step hangs during shutdown in remote partitioning

**Issue番号**: #4431
**状態**: closed | **作成者**: reluxa | **作成日**: 2023-08-10
**ラベル**: type: bug, in: core, has: minimal-example, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/4431

## 内容

**Bug description**
I have an application which uses remote partitioned batch jobs which are sent to the workers via JMS. 
I also have `ThreadPoolTaskExecutor` configured on the worker side, so the chunks can be processed in parallel.
I was testing the graceful shutdown behavior on the worker side. 

One of the testcase was to test what is happening when the processing time of a step on remote side takes longer than the graceful period. 
The expected scenario in this case that after the graceful period expires then the partition step terminates end the step state is going to be `STOPPED` in the database.

In my case, the application just starts hanging, Spring is not able to fully close the spring context in this scenario. It's hanging in an endless loop in `RepeatTemplate.executeInternal()`. This calls `TaskExecutorRepeatTemplate.getNextResult()` there it tries calls  `runnable.expect()` which calls `queue.expect();`. Since spring already tries to Interrupt everything this call will fail with an `InterruptedException` which then will be translated to a `RepeatException`. 

https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L204-L217

Here couple of things can fail: 
- doHandle calls `DefaultExceptionHandler` 
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/exception/DefaultExceptionHandler.java#L37-L39
This can be overridden by a custom ExceptionHandler so no NPE will be thrown.

- in case DEBUG is enabled then NPE can also be thrown here, since the unwrapped throwable is `null`
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L288-L290
This can also be fixed by turning of DEBUG.

- and finally here: 

https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L215-L217

I would expect `running` to be set to false, however it won't happen the RepeatContext is still not complete.

- Using reflect I was able to add an `RepeatListener` to  `RepeatTemplate` which calls the `context.setTerminateOnly()` when the application is shutting down. This allows to break the endless loop here, but after that in `AbstarctStep` , it again tries to rethrow null after it extracted out the cause from this `RepeateException`
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L232


**Environment**
Please provide as many details as possible: Spring Batch version, Java version, which database you use if any, etc
- openjdk version "17.0.7" 2023-04-18 LTS 
- Spring Batch 5.0.2
- Spring Boot 3.1.1
- PostrgeSQL 15.3

**Steps to reproduce**
See above

**Expected behavior**
- after the graceful period Spring shall be able to forcefully close the ApplicationContext
- no NPE or other exception is expected to be thrown.
- the related step state shall be saved using `STOPPED` state in the datatabase.

**Minimal Complete Reproducible example**
TBD, I will try to create a minimalistic example for this. 
[springbatchissue.zip](https://github.com/spring-projects/spring-batch/files/12321216/springbatchissue.zip)
Steps to reproduce:
- unzip
- execute `./gradlew jibDockerBuild` to create a docker image
- start the stack using `docker-compose up`
- check the logs for the worker, immediately after the first message is received by the worker execute `kill -15 1` to kill it

You will see the app won't terminate after the graceful period ends. execute `kill -3 1` and you will see that it's hanging in an endless loop


## コメント

### コメント 1 by mdallos (2024-02-26)

Is there any update on the issue? 

### コメント 2 by vishnumurthy-nd (2025-08-07)

is there any update on this issue? I am also encountering similar issue, when EC2 machine shutdown is intiated I want to ensure all the running jobs will stop executing gracefully so that data processing will be continued by the new machine upon restarting the job

### コメント 3 by fmbenhassine (2025-08-08)

> It's hanging in an endless loop in `RepeatTemplate.executeInternal()`. This calls `TaskExecutorRepeatTemplate.getNextResult()` there it tries calls `runnable.expect()` which calls `queue.expect();`.

I believe this will be fixed with the new implementation of the chunk-oriented processing model that won't rely on `TaskExecutorRepeatTemplate` anymore (see #3950)

I will plan this for v6 and check if the new implementation fixes the issue, otherwise I will debug the case and fix it as needed.

### コメント 4 by fmbenhassine (2025-10-20)

I just wanted to provide a quick update on this. First, @reluxa Thank you for reporting this issue and for providing an example! 

> Here couple of things can fail:

I came to the same conclusions when debugging your sample with the current implementation of the chunk-oriented processing model. As mentioned previously, I believe this will be improved with the new implementation (ie correctly handling interruption signals in the step), but we still need a couple of updates to properly handle the entire scenario: 1) provide a shutdown hook and 2) provide a way to register it on the worker side.

FTR, we have introduced some updates to support graceful shutdown on the manager side (see #4965, #4023, #5028). It is now possible to register a job execution shutdown hook provided by Spring Batch to gracefully stop a job execution. However, in a remote partitioning/chunking setup, there is no job execution running on the worker side, so we need a step execution shutdown hook. This is what I am experimenting with in this branch: https://github.com/spring-projects/spring-batch/commit/8c51363c1636098167da92d95c42e0335997d946. This relies on the new `StoppableStep` interface that is already implemented by `ChunkOrientedStep`. Open point: what is the best time/place to register that shutdown hook?

I did not have time to update your sample to Spring Batch 6 yet, but I will add a comment here when I have further updates. In the meantime, I would be grateful if you could give it a try on your side as well.


### コメント 5 by fmbenhassine (2026-11-02)

> I did not have time to update your sample to Spring Batch 6 yet, but I will add a comment here when I have further updates.

I updated the JMS worker example to Spring Batch 6, using the new chunk-oriented implementation. The original endless loop did not recur, but shutdown still saved the worker steps as `FAILED` instead of `STOPPED`.

That remaining issue is now fixed in cacd319e. When shutdown interrupts concurrent processing, the step now rolls back the current chunk, cancels outstanding processing tasks, and finishes as `STOPPED`. The enclosing flow also finishes as `STOPPED`.

