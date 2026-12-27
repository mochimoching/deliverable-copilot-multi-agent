# Clarify how the retry limit applies to processing and writing in a chunk-oriented step

**Issue番号**: #4321
**状態**: closed | **作成者**: fxpaquette | **作成日**: 2023-03-06
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/4321

## 内容

Regarding the retry() and retryLimit() method that can be added to a faultTolerantStepBuilder.
Example:
```
@Bean
public Step step1(JobRepository jobRepository, PlatformTransactionManager transactionManager) {
	return new StepBuilder("step1", jobRepository)
				.<String, String>chunk(2, transactionManager)
				.reader(itemReader())
				.writer(itemWriter())
				.faultTolerant()
				.retryLimit(3)
				.retry(Exception.class)
				.build();
}
```

The official documentation [here](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic) specifies that 

> The Step allows a limit for the number of times an individual item can be retried

First, the retry limit is not actually the number of retries but rather the maximum number of failed tries, since a limit of 1 one will yield no retries.
Second, in the example above, imagine the following scenario (notice the chunk size is 2 and the retry limit is 3):
An error is thrown on the two first tries for item A.
On the third attempt, item A is written succesfully.
Then, an error is thrown for item B.
Observed result: The step fails immediately for having reached the retry limit of 3.

Is the documentation misleading or there is something I am missing here ?


## コメント

### コメント 1 by fmbenhassine (2023-04-03)

Thank you for opening this issue. We do not exclude that this could be a bug in Spring Batch. However, we are not sure to reproduce your specific problem by piecing things together from code snippets.

If you would like us to spend some time investigating, please spend some time providing a complete yet minimal example that reproduces the problem. To help you in reporting your issue, we have prepared a project template that you can use as a starting point. Please check the [Issue Reporting Guidelines](https://github.com/spring-projects/spring-batch/blob/main/ISSUE_REPORTING.md) for more details about this. You can also check the chunk-scanning sample [here](https://github.com/spring-projects/spring-batch/tree/main/spring-batch-samples#chunk-scanning-sample) (you might need to adapt it to retry items).

Thank you for your collaboration.

### コメント 2 by fxpaquette (2023-05-19)

Hi, sorry for the late response. I've included a minimal example to reproduce the observed behavior.

What I am trying to highlight is the fact that the retry limit (3 in my example) is actually chunk-based, rather than item-based as the docs says [here](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic:~:text=The%20Step%20allows%20a%20limit%20for%20the%20number%20of%20times%20an%20individual%20item%20can%20be%20retried%20and%20a%20list%20of%20exceptions%20that%20are%20%E2%80%9Cretryable%E2%80%9D.%20You%20can%20find%20more%20details%20on%20how%20retry%20works%20in%20retry.)

Also, a retry limit of n yields only n-1 retries.

Here is the output of my [spring-batch-mcve.zip](https://github.com/spring-projects/spring-batch/files/11520066/spring-batch-mcve.zip) example:
```
[main] INFO org.springframework.batch.core.configuration.annotation.BatchRegistrar - Finished Spring Batch infrastructure beans configuration in 18 ms.
[main] INFO org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseFactory - Starting embedded database: url='jdbc:h2:mem:testdb;DB_CLOSE_DELAY=-1;DB_CLOSE_ON_EXIT=false', username='sa'
[main] INFO org.springframework.batch.core.repository.support.JobRepositoryFactoryBean - No database type set, using meta data indicating: H2
[main] INFO org.springframework.batch.core.configuration.annotation.BatchObservabilityBeanPostProcessor - No Micrometer observation registry found, defaulting to ObservationRegistry.NOOP
[main] INFO org.springframework.batch.core.configuration.annotation.BatchObservabilityBeanPostProcessor - No Micrometer observation registry found, defaulting to ObservationRegistry.NOOP
[main] INFO org.springframework.batch.core.launch.support.SimpleJobLauncher - No TaskExecutor has been set, defaulting to synchronous executor.
[main] INFO org.springframework.batch.core.launch.support.SimpleJobLauncher - Job: [SimpleJob: [name=job]] launched with the following parameters: [{}]
[main] INFO org.springframework.batch.core.job.SimpleStepHandler - Executing step: [step]
reading item = 1
reading item = 2
processing item = 1
processing item = 2
About to write chunk: [items=[1, 2], skips=[]]
About to write item: 1
Throwing exception on item 1 Total: 1 exceptions
processing item = 1
processing item = 2
About to write chunk: [items=[1, 2], skips=[]]
About to write item: 1
Throwing exception on item 1 Total: 2 exceptions
processing item = 1
processing item = 2
About to write chunk: [items=[1, 2], skips=[]]
About to write item: 1
writing item = 1
About to write item: 2
Throwing exception on item 2 Total: 3 exceptions
processing item = 1
[main] ERROR org.springframework.batch.core.step.AbstractStep - Encountered an error executing step step in job job
org.springframework.retry.ExhaustedRetryException: Retry exhausted after last attempt in recovery path, but exception is not skippable. ...
FAILED

### コメント 3 by fmbenhassine (2026-12-03)

Thank you for reporting this, @fxpaquette, and sorry for the late follow-up.

In v5, the retry limit is not applied in the same way to all the operations of a chunk: when processing, the limit applies to each item (each item can be processed up to `retryLimit` times), and when writing, the limit applies to the whole chunk. Since the writer is called with all the items of the chunk, the items share the same limit. This is what you observed, since all the failures in your example happen in the writer. Reads, on the other side, are not retried.

Also, the limit is the total number of attempts, including the first one: `retryLimit(3)` means up to three attempts (two retries). This explains the "n - 1 retries" you noticed. So the documentation was indeed not accurate in saying that the limit is for "an individual item".

In v6, the split is still the same as in v5: per item when processing, per chunk when writing (reads can now be retried as well, per item). The new chunk-oriented step builds on the retry support in Spring Framework 7, where the retry state (including the retry count) is created for each call to `RetryTemplate#execute`, and the step makes one such call per read, per processing of an item and per write of a chunk.

The difference in v6 is that the limit is now the number of retries _after_ the first attempt: `retryLimit(3)` means up to four attempts. Since v5 is out of OSS support, I clarified this in the reference documentation of v6 (see 040016b), and I added a note about it in the [migration guide](https://github.com/spring-projects/spring-batch/wiki/Spring-Batch-6.0-Migration-Guide#the-retry-limit-now-counts-retries-not-attempts).
