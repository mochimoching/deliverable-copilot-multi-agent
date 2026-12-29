*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:45:50に生成されました）*

# @OnSkipInRead/@OnSkipInProcess/@OnSkipInWriteメソッドがChunkOrientedStepBuilder#listener(Object)で無視される

**Issue番号**: #5531
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-09-09
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5531

## 内容

**バグの説明**

`ChunkOrientedStepBuilder#listener(Object)`は`@OnSkipInRead`、`@OnSkipInProcess`、`@OnSkipInWrite`をスキャンしません。そのため、リスナーメソッドとしてスキップ系アノテーションの付いたメソッドしか持たないオブジェクトは、リスナープロキシでラップされることも、登録されることもありません。ジョブは正しいスキップ数で完了しますが、スキップのコールバックは一切呼び出されません。

`StepListenerMetaData`は3つのアノテーションすべてを`SkipListener`にマッピングしており、`registerTypedListener`はそれを登録します（[#5347](https://github.com/spring-projects/spring-batch/issues/5347)）。したがって、これらが欠けているのは検出リストだけです。これは#5451（`@BeforeStep`/`@AfterStep`）と同じ漏れです。5.xでは、これは`FaultTolerantStepBuilder#listener(Object)`によって処理されていました。

**環境**

Spring Batch 6.0.5および現在のmain、Java 25、データベースなし。

**期待される動作**

オブジェクトが`SkipListener`を実装している場合と同様に、アノテーションの付いた各メソッドが1回ずつ呼び出されます。

**最小限の完全な再現可能な例**

```java
@Test
void skipAnnotationsShouldBeDetected() throws Exception {
	AtomicInteger skips = new AtomicInteger();
	Object listener = new Object() {

		@OnSkipInRead
		public void onSkipInRead(Throwable t) {
			skips.incrementAndGet();
		}

	};
	Iterator<String> items = List.of("fail", "ok").iterator();
	ChunkOrientedStep<String, String> step = new StepBuilder("step", new ResourcelessJobRepository())
		.<String, String>chunk(1)
		.reader(() -> {
			if (!items.hasNext()) {
				return null;
			}
			String item = items.next();
			if (item.equals("fail")) {
				throw new IllegalStateException();
			}
			return item;
		})
		.writer(chunk -> {
		})
		.faultTolerant()
		.skip(IllegalStateException.class)
		.listener(listener)
		.build();
	StepExecution stepExecution = new StepExecution(1L, "step",
			new JobExecution(1L, new JobInstance(1L, "job"), new JobParameters()));

	step.execute(stepExecution);

	assertEquals(1, stepExecution.getSkipCount()); // passes
	assertEquals(1, skips.get()); // fails: expected <1> but was <0>
}
```

`@OnSkipInProcess`と`@OnSkipInWrite`も同じように動作します。
