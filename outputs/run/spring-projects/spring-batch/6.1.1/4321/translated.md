# チャンク指向ステップにおける処理と書き込みにリトライ上限がどのように適用されるかを明確化

**Issue番号**: #4321
**状態**: closed | **作成者**: fxpaquette | **作成日**: 2023-03-06
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/4321

## 内容

`faultTolerantStepBuilder`に追加できる`retry()`メソッドと`retryLimit()`メソッドについてです。
例：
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

[こちら](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic)の公式ドキュメントには、次のように明記されています。

> Stepでは、個々のアイテムをリトライできる回数に上限を設定できます

第一に、上限を1にするとリトライは一切行われないため、リトライ上限は実際にはリトライの回数ではなく、失敗した試行の最大回数です。
第二に、上記の例で、次のシナリオを想像してください（チャンクサイズが2、リトライ上限が3であることに注意してください）。
アイテムAの最初の2回の試行でエラーがスローされます。
3回目の試行で、アイテムAは正常に書き込まれます。
その後、アイテムBでエラーがスローされます。
観測された結果：リトライ上限の3に達したため、ステップは即座に失敗します。

ドキュメントが誤解を招くものなのでしょうか。それとも、私が何か見落としているのでしょうか？


## コメント

### コメント 1 by fmbenhassine (2023-04-03)

この課題を作成していただきありがとうございます。これがSpring Batchのバグである可能性は排除していません。ただし、コードスニペットをつなぎ合わせるだけでは、あなたの具体的な問題を再現できるかどうか確信が持てません。

調査に時間を割くことをご希望の場合は、お手数ですが、問題を再現する完全かつ最小限のサンプルをご提供ください。課題の報告に役立つよう、出発点として使用できるプロジェクトテンプレートを用意しています。詳細については、[Issue Reporting Guidelines](https://github.com/spring-projects/spring-batch/blob/main/ISSUE_REPORTING.md)をご確認ください。また、[こちら](https://github.com/spring-projects/spring-batch/tree/main/spring-batch-samples#chunk-scanning-sample)のチャンクスキャンのサンプルも確認できます（アイテムをリトライするように調整する必要があるかもしれません）。

ご協力ありがとうございます。

### コメント 2 by fxpaquette (2023-05-19)

こんにちは。返信が遅くなり申し訳ありません。観測された動作を再現する最小限のサンプルを添付しました。

私が強調したいのは、リトライ上限（私の例では3）が、[こちら](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic:~:text=The%20Step%20allows%20a%20limit%20for%20the%20number%20of%20times%20an%20individual%20item%20can%20be%20retried%20and%20a%20list%20of%20exceptions%20that%20are%20%E2%80%9Cretryable%E2%80%9D.%20You%20can%20find%20more%20details%20on%20how%20retry%20works%20in%20retry.)のドキュメントに書かれているようなアイテム単位ではなく、実際にはチャンク単位であるという点です。

また、リトライ上限をnにしても、リトライはn-1回しか行われません。

以下は、私のサンプル [spring-batch-mcve.zip](https://github.com/spring-projects/spring-batch/files/11520066/spring-batch-mcve.zip) の出力です：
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

v5では、リトライ上限はチャンクのすべての操作に同じように適用されるわけではありません。処理時には、上限は各アイテムに適用され（各アイテムは最大`retryLimit`回まで処理できます）、書き込み時には、上限はチャンク全体に適用されます。ライターはチャンクのすべてのアイテムを渡されて呼び出されるため、アイテムは同じ上限を共有します。あなたの例ではすべての失敗がライターで発生しているため、これがあなたの観測した動作です。一方、読み込みはリトライされません。

また、上限は最初の試行を含む試行の総数です。`retryLimit(3)`は最大3回の試行（2回のリトライ）を意味します。これが、お気づきになった「n - 1回のリトライ」の理由です。したがって、上限が「個々のアイテム」に対するものであるというドキュメントの記述は、確かに正確ではありませんでした。

v6でも、区分はv5と同じです。処理時はアイテム単位、書き込み時はチャンク単位です（読み込みも、アイテム単位でリトライできるようになりました）。新しいチャンク指向ステップは、Spring Framework 7のリトライサポートを基盤としています。そこでは、リトライ状態（リトライ回数を含む）は`RetryTemplate#execute`の呼び出しごとに作成され、ステップは、読み込みごと、アイテムの処理ごと、チャンクの書き込みごとに、この呼び出しを1回行います。

v6での違いは、上限が最初の試行の _後_ のリトライ回数になったことです。`retryLimit(3)`は最大4回の試行を意味します。v5はOSSサポートが終了しているため、v6のリファレンスドキュメントでこの点を明確化し（040016b を参照）、[移行ガイド](https://github.com/spring-projects/spring-batch/wiki/Spring-Batch-6.0-Migration-Guide#the-retry-limit-now-counts-retries-not-attempts)にこれに関する注記を追加しました。
