# チャンク指向ステップにおけるリトライ上限が処理と書き込みにどう適用されるかを明確化

**Issue番号**: #4321
**状態**: closed | **作成者**: fxpaquette | **作成日**: 2023-03-06
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/4321

## 内容

`faultTolerantStepBuilder`に追加できる`retry()`メソッドと`retryLimit()`メソッドについてです。
例:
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

[こちら](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic)の公式ドキュメントには次のように記載されています。

> The Step allows a limit for the number of times an individual item can be retried

まず、リトライ上限は実際にはリトライ回数ではなく、失敗する試行の最大回数です。上限が1の場合、リトライは一切行われないためです。
次に、上記の例で、次のシナリオを想定してください（チャンクサイズは2、リトライ上限は3であることに注意してください）:
アイテムAに対する最初の2回の試行でエラーがスローされます。
3回目の試行で、アイテムAは正常に書き込まれます。
その後、アイテムBに対してエラーがスローされます。
観測された結果: リトライ上限の3に達したため、ステップは即座に失敗します。

ドキュメントが誤解を招くのでしょうか、それとも私が何か見落としているのでしょうか？


## コメント

### コメント 1 by fmbenhassine (2023-04-03)

課題をご報告いただきありがとうございます。これがSpring Batchのバグである可能性は否定しません。ただし、コードスニペットを組み合わせるだけでは、ご指摘の問題を再現できるかどうか確信が持てません。

調査に時間を割くことをご希望であれば、問題を再現する、完全かつ最小限のサンプルを提供していただけますようお願いします。課題の報告を支援するため、出発点として使えるプロジェクトテンプレートを用意しています。詳細については[Issue Reporting Guidelines](https://github.com/spring-projects/spring-batch/blob/main/ISSUE_REPORTING.md)をご確認ください。また、チャンクスキャンのサンプルは[こちら](https://github.com/spring-projects/spring-batch/tree/main/spring-batch-samples#chunk-scanning-sample)で確認できます（アイテムをリトライするように調整が必要かもしれません）。

ご協力に感謝します。

### コメント 2 by fxpaquette (2023-05-19)

こんにちは、返信が遅くなり申し訳ありません。観測された動作を再現する最小限のサンプルを含めました。

私が強調したいのは、リトライ上限（私の例では3）が、ドキュメントの[こちら](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic:~:text=The%20Step%20allows%20a%20limit%20for%20the%20number%20of%20times%20an%20individual%20item%20can%20be%20retried%20and%20a%20list%20of%20exceptions%20that%20are%20%E2%80%9Cretryable%E2%80%9D.%20You%20can%20find%20more%20details%20on%20how%20retry%20works%20in%20retry.)に書かれているようなアイテム単位ではなく、実際にはチャンク単位であるという点です。

また、リトライ上限がnの場合、リトライはn-1回しか行われません。

こちらが私の[spring-batch-mcve.zip](https://github.com/spring-projects/spring-batch/files/11520066/spring-batch-mcve.zip)サンプルの出力です:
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

@fxpaquette さん、ご報告ありがとうございます。また、フォローアップが遅くなり申し訳ありません。

v5では、リトライ上限はチャンクのすべての操作に同じ方法で適用されるわけではありません。処理時には上限が各アイテムに適用され（各アイテムは最大`retryLimit`回処理できます）、書き込み時には上限がチャンク全体に適用されます。ライターはチャンクのすべてのアイテムとともに呼び出されるため、アイテム同士が同じ上限を共有します。これはあなたが観測した内容のとおりで、例におけるすべての失敗がライターで発生しているためです。一方、読み取りはリトライされません。

また、上限は最初の試行を含む試行の合計回数です。`retryLimit(3)`は最大3回の試行（2回のリトライ）を意味します。これが、あなたが気付いた「n - 1回のリトライ」の説明になります。したがって、上限が「個々のアイテム」に対するものだと述べているドキュメントは、確かに正確ではありませんでした。

v6でも、この区分はv5と同じです。処理時はアイテム単位、書き込み時はチャンク単位です（読み取りもアイテム単位でリトライできるようになりました）。新しいチャンク指向ステップは、Spring Framework 7のリトライサポートの上に構築されています。そこでは、リトライ状態（リトライ回数を含む）が`RetryTemplate#execute`の呼び出しごとに作成され、ステップは読み取りごと、アイテムの処理ごと、チャンクの書き込みごとに、そのような呼び出しを1回行います。

v6での違いは、上限が最初の試行_以降の_リトライ回数になったことです。`retryLimit(3)`は最大4回の試行を意味します。v5はOSSサポートが終了しているため、v6のリファレンスドキュメントでこの点を明確化し（040016bを参照）、[移行ガイド](https://github.com/spring-projects/spring-batch/wiki/Spring-Batch-6.0-Migration-Guide#the-retry-limit-now-counts-retries-not-attempts)にもこれに関する注記を追加しました。
