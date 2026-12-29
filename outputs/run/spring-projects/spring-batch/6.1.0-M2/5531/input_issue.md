# @OnSkipInRead/@OnSkipInProcess/@OnSkipInWrite methods are ignored by ChunkOrientedStepBuilder#listener(Object)

**Issue番号**: #5531
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-09-09
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5531

## 内容

**Bug description**

`ChunkOrientedStepBuilder#listener(Object)` does not scan for `@OnSkipInRead`, `@OnSkipInProcess` and `@OnSkipInWrite`, so an object whose only listener methods carry skip annotations is never wrapped in a listener proxy nor registered. The job completes with correct skip counts, but no skip callback is invoked.

`StepListenerMetaData` maps all three annotations to `SkipListener` and `registerTypedListener` registers it (#5347), so only the detection list is missing them. Same gap as #5451 (`@BeforeStep`/`@AfterStep`); in 5.x this was handled by `FaultTolerantStepBuilder#listener(Object)`.

**Environment**

Spring Batch 6.0.5 and current main, Java 25, no database.

**Expected behavior**

Each annotated method is invoked once, as when the object implements `SkipListener`.

**Minimal Complete Reproducible example**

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

`@OnSkipInProcess` and `@OnSkipInWrite` behave the same way.
