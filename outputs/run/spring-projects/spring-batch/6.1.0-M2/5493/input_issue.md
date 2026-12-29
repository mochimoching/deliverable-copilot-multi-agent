# ChunkOrientedStep scan mode passes the processed chunk to ChunkListener#beforeChunk and silently drops scan items when the listener throws

**Issue番号**: #5493
**状態**: closed | **作成者**: alpin87 | **作成日**: 2026-08-14
**ラベル**: type: bug, in: core, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5493

## 内容

**Bug description**

In `ChunkOrientedStep`, scan mode violates the documented `ChunkListener` contract in a way that can end in **silent item loss**: the step reports `COMPLETED` while items that were read are neither written nor registered as skips.

Three related violations, all reproduced on current `main`:

1. **`beforeChunk` receives the processed chunk (`Chunk<O>`) during scan mode.** The reference documentation ([`intercepting-execution.adoc`](https://github.com/spring-projects/spring-batch/blob/main/spring-batch-docs/modules/ROOT/pages/step/chunk-oriented-processing/intercepting-execution.adoc)) and the javadoc both state that `beforeChunk(Chunk<I>)` is called "after reading a chunk of items but before processing start". In scan mode, `ChunkOrientedStep` builds the single-item chunk from the *processed* items (`O item = tracker.pollNextScanItem()`) and passes it to `beforeChunk` — lines 512 (sequential) and 425 (concurrent). With a recording listener on an `<String, Integer>` step, `beforeChunk` observes `[String, String, String]` for the normal chunk and then `[Integer, Integer, Integer]` during scan. This only compiles because `CompositeChunkListener` declares the raw signature `beforeChunk(Chunk)` (line 127) instead of `beforeChunk(Chunk<I>)`.

2. **A contract-conforming listener then breaks the step silently.** A listener that iterates the chunk as `Chunk<I>` — exactly as documented — throws `ClassCastException` when scan mode hands it `O` items. The scan loop's generic catch swallows the exception, but the scan item has already been removed from `ChunkTracker`'s queue (`LinkedList#poll`, no re-queue path), so it is neither written nor counted as a skip, and no `SkipListener` is notified. The step then completes:

    ```
    readCount=3 writeCount=0 writeSkipCount=0 filterCount=0 exitStatus=COMPLETED
    ```

    All three items are gone — including item 1, which would have been written successfully. Because the step is `COMPLETED`, a job restart does not re-execute it, so the loss is unrecoverable. Note the asymmetry: the same throwing listener on the *normal* (non-scan) path fails the step with `FAILED`, as the documentation promises ("Errors must be handled in the implementation or the step will terminate"). Only the scan path swallows.

3. **The callbacks fire in concurrent steps.** The reference documentation and the javadoc of all three `ChunkListener` methods state "This method is not called in concurrent steps", and the concurrent normal path indeed never calls them — but the concurrent *scan* path does (lines 425/428). The "not called in concurrent steps" clarification was added deliberately in 20eaa7bf (Jan 2026); the scan-mode listener invocations were added later in 05b24845 (Apr 2026), which suggests an oversight in that refactoring rather than a doc lag.

**Environment**

- Spring Batch `main` at 9286ba16 (6.1.0-SNAPSHOT)
- Java 21 (Corretto 21.0.10), H2 via the standard test infrastructure

**Steps to reproduce**

The combination that triggers item loss:

1. A `ChunkOrientedStep` with `faultTolerant()` and a permissive skip policy, where input and output types differ (`I != O`, e.g. `<String, Integer>`).
2. A chunk write failure, so the step enters scan mode.
3. A `ChunkListener` that uses the chunk it receives as `Chunk<I>` (per the documented contract).

During scan, the framework passes `O` items to the listener → the listener throws `ClassCastException` through no fault of its own → the scan loop swallows it and drops the polled item → the step completes with items unaccounted for.

**Expected behavior**

- `beforeChunk` only ever receives a chunk of input items (`Chunk<I>`), per the reference documentation — or is not invoked at all for scan transactions (the original chunk already received its `beforeChunk`/`onChunkError` callbacks).
- `ChunkListener` is never invoked in concurrent steps, matching the documented note.
- A `ChunkListener` exception terminates the step (as on the normal path); it must never cause an item to silently disappear. For any `COMPLETED` step, `readCount == writeCount + writeSkipCount + filterCount` should hold.
- `CompositeChunkListener` uses the typed signatures (`beforeChunk(Chunk<I>)`, `afterChunk(Chunk<O>)`) so that this class of mismatch fails at compile time.

Removing the `beforeChunk`/`afterChunk` calls from the scan branches (lines 512/515 and 425/428) and letting listener exceptions propagate in scan mode like they do on the normal path would restore all of the above. I am happy to submit a PR with the fix and these tests once maintainers confirm the intended direction (drop the scan-mode callbacks vs. redefine their semantics).

**Minimal Complete Reproducible example**

Failing tests, written against the same test infrastructure as `ChunkOrientedStepScanModeIntegrationTests` (drop into `spring-batch-core/src/test/java/org/springframework/batch/core/step/item/`):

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

Two further tests confirm the boundaries of the behavior (omitted for brevity, available on request): the same recording listener registered on a step with `.taskExecutor(new SimpleAsyncTaskExecutor())` observes `[Integer, Integer, Integer]` — i.e. the callbacks fire in a concurrent step during scan despite the documented note — and a deliberately-throwing listener on the *normal* path fails the step with `FAILED` as documented, confirming that only the scan path swallows listener exceptions.

Related but distinct issues in the same area: #5490 (processor not re-invoked during scan), #5468 (`@OnChunkError` annotation registration), #5466 (duplicate listener invocation).


## コメント

### コメント 1 by fmbenhassine (2026-08-25)

Thank you for opening this issue and for providing a reproducer. All reported points are valid!

The call to the chunk listener in the concurrent scan path was introduced inadvertently, I will fix that. Moreover, I believe the fact that `CompositeChunkListener` declares the raw `Chunk` type in `beforeChunk`, `afterChunk` and `onChunkError`, is what allowed an input/output chunk mix-up to compile in the first place.

I planned the fix for the next release.
