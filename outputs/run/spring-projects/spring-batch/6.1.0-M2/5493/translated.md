*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 15:00:08に生成されました）*

# ChunkOrientedStepのスキャンモードが処理済みチャンクをChunkListener#beforeChunkに渡し、リスナーが例外をスローするとスキャン対象アイテムを暗黙的に破棄する

**Issue番号**: #5493
**状態**: closed | **作成者**: alpin87 | **作成日**: 2026-08-14
**ラベル**: type: bug, in: core, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5493

## 内容

**バグの説明**

`ChunkOrientedStep`のスキャンモードは、ドキュメント化されている`ChunkListener`の契約に違反しており、その結果**暗黙的なアイテムの消失**に至る可能性があります。つまり、読み込まれたアイテムが書き込まれもスキップとして登録されもしないまま、ステップが`COMPLETED`を報告します。

関連する違反は3つあり、すべて現在の`main`で再現しています。

1. **スキャンモード中に、`beforeChunk`が処理済みチャンク（`Chunk<O>`）を受け取ります。** リファレンスドキュメント（[`intercepting-execution.adoc`](https://github.com/spring-projects/spring-batch/blob/main/spring-batch-docs/modules/ROOT/pages/step/chunk-oriented-processing/intercepting-execution.adoc)）とjavadocはどちらも、`beforeChunk(Chunk<I>)`は「アイテムのチャンクを読み込んだ後、処理を開始する前に」呼び出されると述べています。スキャンモードでは、`ChunkOrientedStep`は*処理済み*アイテムから単一アイテムのチャンクを構築し（`O item = tracker.pollNextScanItem()`）、それを`beforeChunk`に渡します（512行目（逐次）と425行目（並行））。`<String, Integer>`のステップに記録用リスナーを設定すると、`beforeChunk`は通常のチャンクでは`[String, String, String]`を、その後のスキャン中には`[Integer, Integer, Integer]`を観測します。これがコンパイルできてしまうのは、`CompositeChunkListener`が`beforeChunk(Chunk<I>)`ではなく、raw型のシグネチャ`beforeChunk(Chunk)`を宣言しているため（127行目）にほかなりません。

2. **その結果、契約に準拠したリスナーがステップを暗黙的に壊します。** ドキュメントのとおりにチャンクを`Chunk<I>`として反復処理するリスナーは、スキャンモードから`O`のアイテムを渡されると`ClassCastException`をスローします。スキャンループの汎用的なcatchがこの例外を握りつぶしますが、スキャン対象アイテムはすでに`ChunkTracker`のキューから削除されている（`LinkedList#poll`、再キューイングの経路なし）ため、書き込まれることもスキップとしてカウントされることもなく、`SkipListener`にも一切通知されません。その後、ステップは完了します。

    ```
    readCount=3 writeCount=0 writeSkipCount=0 filterCount=0 exitStatus=COMPLETED
    ```

    3つのアイテムはすべて失われます。これには、本来なら正常に書き込まれていたはずのアイテム1も含まれます。ステップが`COMPLETED`であるため、ジョブを再起動してもこのステップは再実行されず、消失したアイテムは回復できません。非対称性に注意してください。同じ例外をスローするリスナーでも、*通常*（非スキャン）の経路では、ドキュメントが約束しているとおり（「エラーは実装内で処理しなければならず、そうしないとステップは終了します」）ステップは`FAILED`で失敗します。握りつぶすのはスキャン経路だけです。

3. **並行ステップでコールバックが発火します。** リファレンスドキュメントと、`ChunkListener`の3つのメソッドすべてのjavadocには「このメソッドは並行ステップでは呼び出されません」と記載されており、実際に並行の通常経路では決して呼び出されません。しかし、並行の*スキャン*経路では呼び出されます（425/428行目）。「並行ステップでは呼び出されない」という明確化は20eaa7bf（2026年1月）で意図的に追加されたものです。スキャンモードでのリスナー呼び出しはその後の05b24845（2026年4月）で追加されており、ドキュメントの更新遅れというよりも、そのリファクタリングにおける見落としであることを示唆しています。

**環境**

- Spring Batch `main`の9286ba16時点（6.1.0-SNAPSHOT）
- Java 21（Corretto 21.0.10）、標準のテストインフラストラクチャ経由のH2

**再現手順**

アイテムの消失を引き起こす組み合わせは次のとおりです。

1. `faultTolerant()`と寛容なスキップポリシーを設定した`ChunkOrientedStep`で、入力と出力の型が異なるもの（`I != O`、例: `<String, Integer>`）。
2. チャンクの書き込み失敗。これによりステップがスキャンモードに入ります。
3. 受け取ったチャンクを（ドキュメント化された契約に従って）`Chunk<I>`として使用する`ChunkListener`。

スキャン中に、フレームワークが`O`のアイテムをリスナーに渡す → リスナーが自身には何の落ち度もなく`ClassCastException`をスローする → スキャンループがそれを握りつぶし、キューから取り出したアイテムを破棄する → 行方のわからないアイテムを残したままステップが完了する、という流れになります。

**期待される動作**

- `beforeChunk`は、リファレンスドキュメントのとおり、入力アイテムのチャンク（`Chunk<I>`）のみを受け取ること。あるいは、スキャンのトランザクションでは一切呼び出されないこと（元のチャンクはすでに`beforeChunk`/`onChunkError`のコールバックを受けています）。
- `ChunkListener`は、ドキュメントの注記のとおり、並行ステップでは決して呼び出されないこと。
- `ChunkListener`の例外は（通常経路と同様に）ステップを終了させること。アイテムが暗黙的に消える原因には決してなってはなりません。`COMPLETED`となったすべてのステップについて、`readCount == writeCount + writeSkipCount + filterCount`が成り立つべきです。
- `CompositeChunkListener`は型付きのシグネチャ（`beforeChunk(Chunk<I>)`、`afterChunk(Chunk<O>)`）を使用し、この種の不一致がコンパイル時に失敗するようにすること。

スキャンの分岐（512/515行目と425/428行目）から`beforeChunk`/`afterChunk`の呼び出しを削除し、スキャンモードでも通常経路と同様にリスナーの例外を伝播させれば、上記のすべてが回復します。意図する方向性（スキャンモードのコールバックを廃止するか、そのセマンティクスを再定義するか）をメンテナーの方々に確認いただければ、修正とこれらのテストを含むPRを喜んで提出します。

**最小限の完全な再現可能な例**

`ChunkOrientedStepScanModeIntegrationTests`と同じテストインフラストラクチャを使って書かれた、失敗するテストです（`spring-batch-core/src/test/java/org/springframework/batch/core/step/item/`に配置してください）。

```java
class ReproScanModeChunkListenerTests {

	static final List<String> beforeChunkItemClasses = new CopyOnWriteArrayList<>();

	static class RecordingChunkListener implements ChunkListener<String, Integer> {
		@Override
		public void beforeChunk(Chunk<String> chunk) {
			for (Object item : chunk.getItems()) {
				beforeChunkItemClasses.add(item.getClass().getSimpleName());
			}
		}
	}

	/** Uses the chunk exactly as the beforeChunk(Chunk&lt;I&gt;) contract advertises. */
	static class TypedChunkListener implements ChunkListener<String, Integer> {
		@Override
		public void beforeChunk(Chunk<String> chunk) {
			for (String item : chunk) {
				item.length();
			}
		}
	}

	@Test
	void sequentialScanPassesProcessedItemsToBeforeChunk() throws Exception {
		beforeChunkItemClasses.clear();
		ApplicationContext context = new AnnotationConfigApplicationContext(TestConfiguration.class,
				RecordingStepConfiguration.class);
		JobExecution jobExecution = context.getBean(JobOperator.class)
			.start(context.getBean(Job.class), new JobParameters());

		assertEquals(ExitStatus.COMPLETED.getExitCode(), jobExecution.getExitStatus().getExitCode());
		// fails: [String, String, String, Integer, Integer, Integer]
		assertEquals(List.of("String", "String", "String"), beforeChunkItemClasses);
	}

	@Test
	void typedListenerCausesSilentItemLossDuringScan() throws Exception {
		ApplicationContext context = new AnnotationConfigApplicationContext(TestConfiguration.class,
				TypedListenerStepConfiguration.class);
		JobExecution jobExecution = context.getBean(JobOperator.class)
			.start(context.getBean(Job.class), new JobParameters());

		StepExecution stepExecution = jobExecution.getStepExecutions().iterator().next();
		// step COMPLETED, but read=3, write=0, skip=0 -- fails: all items lost
		assertEquals(stepExecution.getReadCount(),
				stepExecution.getWriteCount() + stepExecution.getWriteSkipCount() + stepExecution.getFilterCount());
	}

	@Configuration
	static class RecordingStepConfiguration {
		@Bean
		public Step step(JobRepository jobRepository, JdbcTransactionManager transactionManager) {
			return new ChunkOrientedStepBuilder<String, Integer>(jobRepository, 3)
				.reader(new ListItemReader<>(List.of("1", "2", "3")))
				.processor(Integer::parseInt)
				.writer(chunk -> {
					for (Integer item : chunk) {
						if (item == 2 || item == 3) {
							throw new RuntimeException("Simulated write error for item: " + item);
						}
					}
				})
				.transactionManager(transactionManager)
				.faultTolerant()
				.skipPolicy(new AlwaysSkipItemSkipPolicy())
				.listener(new RecordingChunkListener())
				.build();
		}
	}

	@Configuration
	static class TypedListenerStepConfiguration {
		@Bean
		public Step step(JobRepository jobRepository, JdbcTransactionManager transactionManager) {
			// same as above, with .listener(new TypedChunkListener())
			return new ChunkOrientedStepBuilder<String, Integer>(jobRepository, 3)
				.reader(new ListItemReader<>(List.of("1", "2", "3")))
				.processor(Integer::parseInt)
				.writer(chunk -> {
					for (Integer item : chunk) {
						if (item == 2 || item == 3) {
							throw new RuntimeException("Simulated write error for item: " + item);
						}
					}
				})
				.transactionManager(transactionManager)
				.faultTolerant()
				.skipPolicy(new AlwaysSkipItemSkipPolicy())
				.listener(new TypedChunkListener())
				.build();
		}
	}

}
```

さらに2つのテストで、この動作の境界を確認しています（簡潔にするため省略していますが、ご要望があれば提供します）。1つ目は、同じ記録用リスナーを`.taskExecutor(new SimpleAsyncTaskExecutor())`を設定したステップに登録すると`[Integer, Integer, Integer]`を観測するというものです。つまり、ドキュメントの注記に反して、並行ステップでもスキャン中にコールバックが発火します。2つ目は、*通常*経路で意図的に例外をスローするリスナーが、ドキュメントのとおりステップを`FAILED`で失敗させるというもので、リスナーの例外を握りつぶすのがスキャン経路だけであることを裏付けています。

同じ領域における、関連はあるものの別個の課題: [#5490](https://github.com/spring-projects/spring-batch/issues/5490)（スキャン中にプロセッサーが再呼び出しされない）、[#5468](https://github.com/spring-projects/spring-batch/issues/5468)（`@OnChunkError`アノテーションの登録）、[#5466](https://github.com/spring-projects/spring-batch/issues/5466)（リスナーの重複呼び出し）。


## コメント

### コメント 1 by fmbenhassine (2026-08-25)

この課題を起票し、再現コードを提供していただきありがとうございます。報告された点はすべて妥当です！

並行スキャン経路におけるチャンクリスナーの呼び出しは、誤って導入されたものです。これは私が修正します。さらに、`CompositeChunkListener`が`beforeChunk`、`afterChunk`、`onChunkError`でrawの`Chunk`型を宣言していることが、そもそも入力チャンクと出力チャンクの取り違えがコンパイルできてしまった原因だと考えています。

修正は次のリリースに予定しました。
