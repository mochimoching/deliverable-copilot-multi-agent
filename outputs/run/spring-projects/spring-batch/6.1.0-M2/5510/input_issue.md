# Clarify retryable reads compatibility with forward-only semantics

**Issue番号**: #5510
**状態**: closed | **作成者**: bcaillard | **作成日**: 2026-08-31
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5510

## 内容

**Bug description**

The retry mechanism in the `doRead` method of `ChunkOrientedStep` does not appear to be compatible with the Spring Batch paradigm. This is because readers are, by their very nature, forward-only (unless I've missed something in the latest version?); therefore, if I retry the read, I read the next element but do not re-execute the read for the element that caused the error.
 
 
**Environment**
 
- Spring Batch Core 6.0.4
- Spring Boot Batch 4.1.0
 
 
**Steps to reproduce**

```
@Bean
public Job readRetryExempleJob(final JobRepository jobRepository, final Step readRetryExempleStep) {
	return new JobBuilder("readRetryExempleJob", jobRepository)
			.start(readRetryExempleStep)
			.build();
}
 
@Bean
public Step readRetryExempleStep(final JobRepository jobRepository, final PlatformTransactionManager transactionManager) {
	// retry policy configuration
	final int maxRetries = 3;
	final Set<Class<? extends Throwable>> retryableExceptions = Set.of(NumberFormatException.class);
	final RetryPolicy retryPolicy = RetryPolicy.builder()
											   .maxRetries(maxRetries)
											   .includes(retryableExceptions)
											   .build();
 
	// skip policy configuration
	final int skipLimit = Integer.MAX_VALUE;
	final Set<Class<? extends Throwable>> skippableExceptions = Set.of(NumberFormatException.class);
	final SkipPolicy skipPolicy = new LimitCheckingExceptionHierarchySkipPolicy(skippableExceptions, skipLimit);
 
	return new StepBuilder("readRetryExempleStep", jobRepository)
			.<String, String>chunk(5)
			.transactionManager(transactionManager)
			.reader(exempleItemReader())
			.writer(new ListItemWriter<>())
			.listener(new LoggerItemReadListener())
			.faultTolerant()
			.retryPolicy(retryPolicy)
			.retryListener(new LoggerRetryListener())
			.skipPolicy(skipPolicy)
			.build();
}
 
@Bean
@StepScope
public ExempleItemReader exempleItemReader() {
	final List<String> input = List.of(
		"1", "Poison pill", "2", "3", "4", "5",
		"6", "7", "8", "9", "10"
	);
	return new ExempleItemReader(input);
}
 
@Slf4j
static class ExempleItemReader extends ListItemReader<String> {
 
	public ExempleItemReader(final List<String> list) {
		super(list);
	}
 
	@Override
	public @Nullable String read() {
		log.info("ExempleItemReader#read");
		final String read = super.read();

		if (Objects.nonNull(read)) {
			try {
				// will throw NumberFormatException for "Poison pill"
				Integer.parseInt(read);
				log.debug("Read item number : {}", read);
			} catch (final NumberFormatException e) {
				log.error("Error while reading item : {}", read, e);
				throw e;
			}
		}

		return read;
	} 
}
 
@Slf4j
static class LoggerRetryListener implements RetryListener {
 
	@Override
	public void onRetryableExecution(final RetryPolicy retryPolicy, final Retryable<?> retryable, final RetryState retryState) {
		RetryListener.super.onRetryableExecution(retryPolicy, retryable, retryState);
	}
 
	@Override
	public void beforeRetry(final RetryPolicy retryPolicy, final Retryable<?> retryable, final RetryState retryState) {
		log.info("LoggerRetryListener#beforeRetry: retryPolicy={}, retryable={}, retryState={}", retryPolicy, retryable, retryState);
		RetryListener.super.beforeRetry(retryPolicy, retryable, retryState);
	}
 
	@Override
	public void beforeRetry(final RetryPolicy retryPolicy, final Retryable<?> retryable) {
		log.info("LoggerRetryListener#beforeRetry: retryPolicy={}, retryable={}", retryPolicy, retryable);
		RetryListener.super.beforeRetry(retryPolicy, retryable);
	}
 
	@Override
	public void onRetrySuccess(final RetryPolicy retryPolicy, final Retryable<?> retryable, @Nullable final Object result) {
		log.info("LoggerRetryListener#onRetrySuccess: retryPolicy={}, retryable={}, result={}", retryPolicy, retryable, result);
		RetryListener.super.onRetrySuccess(retryPolicy, retryable, result);
	}
 
	@Override
	public void onRetryFailure(final RetryPolicy retryPolicy, final Retryable<?> retryable, final Throwable throwable) {
		log.error("LoggerRetryListener#onRetryFailure: retryPolicy={}, retryable={}, throwable={}", retryPolicy, retryable, throwable.getMessage(), throwable);
		RetryListener.super.onRetryFailure(retryPolicy, retryable, throwable);
	}
 
	@Override
	public void onRetryPolicyExhaustion(final RetryPolicy retryPolicy, final Retryable<?> retryable, final RetryException exception) {
		log.error("LoggerRetryListener#onRetryPolicyExhaustion: retryPolicy={}, retryable={}, exception={}", retryPolicy, retryable, exception.getMessage(), exception);
		RetryListener.super.onRetryPolicyExhaustion(retryPolicy, retryable, exception);
	}
 
	@Override
	public void onRetryPolicyInterruption(final RetryPolicy retryPolicy, final Retryable<?> retryable, final RetryException exception) {
		log.error("LoggerRetryListener#onRetryPolicyInterruption: retryPolicy={}, retryable={}, exception={}", retryPolicy, retryable, exception.getMessage(), exception);
		RetryListener.super.onRetryPolicyInterruption(retryPolicy, retryable, exception);
	}
 
	@Override
	public void onRetryPolicyTimeout(final RetryPolicy retryPolicy, final Retryable<?> retryable, final RetryException exception) {
		log.error("LoggerRetryListener#onRetryPolicyTimeout: retryPolicy={}, retryable={}, exception={}", retryPolicy, retryable, exception.getMessage(), exception);
		RetryListener.super.onRetryPolicyTimeout(retryPolicy, retryable, exception);
	}

}
 
@Slf4j
static class LoggerItemReadListener implements ItemReadListener<String> {
 
	@Override
	public void beforeRead() {
		log.info("LoggerItemReadListener#beforeRead");
		ItemReadListener.super.beforeRead();
	}
 
	@Override
	public void afterRead(final String item) {
		log.info("LoggerItemReadListener#afterRead: item={}", item);
		ItemReadListener.super.afterRead(item);
	}
 
	@Override
	public void onReadError(final Exception ex) {
		log.error("LoggerItemReadListener#onReadError: exception={}", ex.getMessage(), ex);
		ItemReadListener.super.onReadError(ex);
	}
 
}
```
 
 
The ‘Poison pill’ retry triggers the reading of the next line (item=2). And since the next line is valid, the retry attempt is considered ‘success’ (`RetryListener#onRetrySuccess`).
 
Output :
 
```
Executing step: [readRetryExempleStep]
LoggerItemReadListener#beforeRead
ExempleItemReader#read
LoggerItemReadListener#afterRead: item=1
LoggerItemReadListener#beforeRead
ExempleItemReader#read
Error while reading item : Poison pill
java.lang.NumberFormatException: For input string: "Poison pill"
<stacktrace>
LoggerRetryListener#beforeRetry: retryPolicy=DefaultRetryPolicy[includes=[java.lang.NumberFormatException], backOff=ExponentialBackOff[initialInterval=1000, jitter=0, multiplier=1.0, maxInterval=9223372036854775807, maxElapsedTime=9223372036854775807, maxAttempts=3]], retryable=org.springframework.batch.core.step.item.ChunkOrientedStep$1@5ae66c98, retryState=RetryState: retryCount=1, exceptions=[java.lang.NumberFormatException: For input string: "Poison pill"]
LoggerRetryListener#beforeRetry: retryPolicy=DefaultRetryPolicy[includes=[java.lang.NumberFormatException], backOff=ExponentialBackOff[initialInterval=1000, jitter=0, multiplier=1.0, maxInterval=9223372036854775807, maxElapsedTime=9223372036854775807, maxAttempts=3]], retryable=org.springframework.batch.core.step.item.ChunkOrientedStep$1@5ae66c98
ExempleItemReader#read
LoggerRetryListener#onRetrySuccess: retryPolicy=DefaultRetryPolicy[includes=[java.lang.NumberFormatException], backOff=ExponentialBackOff[initialInterval=1000, jitter=0, multiplier=1.0, maxInterval=9223372036854775807, maxElapsedTime=9223372036854775807, maxAttempts=3]], retryable=org.springframework.batch.core.step.item.ChunkOrientedStep$1@5ae66c98, result=2
LoggerItemReadListener#afterRead: item=2
LoggerItemReadListener#beforeRead
ExempleItemReader#read
LoggerItemReadListener#afterRead: item=3
LoggerItemReadListener#beforeRead
ExempleItemReader#read
 ```
 
**Expected behavior**

Two possibilities:

- Either we remove the option to retry within the reader. Are there really any use cases for this?
- Or we need behaviour similar to the existing one : 
  - First attempt: Read Poison pill
  - First retry: Read Poison pill
  - Nth retry: Read Poison pill
  - If the maximum number of retry attempts is reached, call ItemReadListener#onReadError. Then we determine whether it is skippable or not.
 

## コメント

### コメント 1 by fmbenhassine (2026-09-03)

Thank you for raising this. I think there are two separate things that are mixed in the diagnosis.

First, retryable reads are intended to recover from transient failures (a dropped connection that may be re-established, a lock wait that resolves on its own, etc). `NumberFormatException` in the example you shared isn't transient: it's going to fail exactly the same way no matter how many times you retry it. That's a `SkipPolicy` concern, not a `RetryPolicy` one. So that example is really configuring a retry for something that should rather be a skip.

Second, and this is the part worth documenting better: retry on read is actually compatible with the forward-only contract, but it's a contract the reader itself has to uphold, not enforced by the framework. This is safe as long as the reader does not advance its internal position until it is about to return an item successfully (`ExempleItemReader` doesn't do that: `super.read()` runs first, effectively consuming "Poison pill" from the underlying list, and validation happens after and might throw an exception). 

The last paragraph in the [section about readers](https://docs.spring.io/spring-batch/reference/readers-and-writers/item-reader.html) mentions the forward-only expectation and explains the exception for the transactional-rollback case, but not for retries, which I think is the gap that led to reading this as a fundamental incompatibility.

I will update the reference docs and Javadocs to clarify these details in the reader's contract explicitly, and see if we can add a code example to illustrate things.

