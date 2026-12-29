*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:28:37に生成されました）*

# リトライ可能な読み取りと前進専用(forward-only)セマンティクスとの互換性を明確化

**Issue番号**: #5510
**状態**: closed | **作成者**: bcaillard | **作成日**: 2026-08-31
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5510

## 内容

**バグの説明**

`ChunkOrientedStep`の`doRead`メソッドにおけるリトライの仕組みは、Spring Batchのパラダイムと互換性がないように見えます。リーダーはその性質上、前進専用(forward-only)だからです（最新バージョンで私が何か見落としていなければ、ですが）。そのため、読み取りをリトライすると、次の要素を読み取ることになり、エラーの原因となった要素の読み取りは再実行されません。
 
 
**環境**
 
- Spring Batch Core 6.0.4
- Spring Boot Batch 4.1.0
 
 
**再現手順**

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
 
 
「Poison pill」のリトライによって、次の行（item=2）の読み取りが発生します。そして次の行は有効であるため、リトライの試行は「成功」とみなされます（`RetryListener#onRetrySuccess`）。
 
出力:
 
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
 
**期待される動作**

2つの可能性があります:

- リーダー内でリトライするオプションを削除する。これに本当にユースケースはあるのでしょうか？
- または、既存のものと同様の動作が必要です:
  - 最初の試行: Poison pillを読み取る
  - 1回目のリトライ: Poison pillを読み取る
  - N回目のリトライ: Poison pillを読み取る
  - リトライの最大試行回数に達した場合は、`ItemReadListener#onReadError`を呼び出す。その後、スキップ可能かどうかを判定する。
 

## コメント

### コメント 1 by fmbenhassine (2026-09-03)

ご報告ありがとうございます。この診断では、2つの別々の事柄が混同されていると思います。

第一に、リトライ可能な読み取りは、一時的な障害（再確立される可能性のある接続の切断、自然に解消するロック待ちなど）からの回復を目的としています。共有いただいた例の`NumberFormatException`は一時的なものではありません。何度リトライしても、まったく同じように失敗します。これは`RetryPolicy`ではなく、`SkipPolicy`の関心事です。つまりこの例は、本来スキップとすべきものに対してリトライを設定していることになります。

第二に、こちらがよりしっかりドキュメント化する価値のある部分ですが、読み取り時のリトライは、実際には前進専用(forward-only)の契約と互換性があります。ただし、それはリーダー自身が守らなければならない契約であり、フレームワークによって強制されるものではありません。リーダーが、アイテムを正常に返す直前まで内部の位置を進めない限り、これは安全です（`ExempleItemReader`はそうなっていません。`super.read()`が最初に実行され、基になるリストから「Poison pill」を事実上消費してしまい、検証はその後に行われて例外をスローする可能性があります）。

[リーダーに関するセクション](https://docs.spring.io/spring-batch/reference/readers-and-writers/item-reader.html)の最後の段落では、前進専用であるという想定に触れ、トランザクションのロールバックの場合の例外について説明していますが、リトライについては説明していません。これが、根本的な非互換性であるという解釈につながったギャップだと思います。

リファレンスドキュメントとJavadocを更新して、リーダーの契約におけるこれらの詳細を明示的に明確化し、説明のためのコード例を追加できるか検討します。
