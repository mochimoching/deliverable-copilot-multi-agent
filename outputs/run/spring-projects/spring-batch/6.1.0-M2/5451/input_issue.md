# @BeforeStep/@AfterStep methods are ignored by ChunkOrientedStepBuilder#listener(Object)

**Issue番号**: #5451
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-07-07
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5451

## 内容

I searched existing issues and found related listener-registration issues such as #5092, #5094, and #5347, but I could not find a duplicate for this specific case.

**Bug description**

`ChunkOrientedStepBuilder#listener(Object)` ignores annotation-based listeners that only declare `@BeforeStep` or `@AfterStep` methods.

The same object is registered if it also has another chunk/item listener annotation, such as `@BeforeRead`.

**Environment**

Spring Batch: 6.0.4
Java: 21

**Steps to reproduce**

Register a POJO with only a step-level listener annotation on a chunk-oriented step:

```java
AtomicInteger called = new AtomicInteger();

Object listener = new Object() {

    @BeforeStep
    public void beforeStep(StepExecution stepExecution) {
        called.incrementAndGet();
    }

};

ChunkOrientedStep<String, String> step = new StepBuilder("step", new ResourcelessJobRepository())
        .<String, String>chunk(1)
        .reader(new ListItemReader<>(List.of("item")))
        .writer(chunk -> {
        })
        .listener(listener)
        .build();

step.execute(new StepExecution("step", new JobExecution(1L, new JobInstance(1L, "job"), new JobParameters())));

assertThat(called).hasValue(1); // currently 0
```

**Expected behavior**

`@BeforeStep` and `@AfterStep` methods should be detected by `ChunkOrientedStepBuilder#listener(Object)`.

**Minimal Complete Reproducible example**

The snippet above reproduces the issue.


## コメント

### コメント 1 by seonwooj0810 (2026-07-15)

Would the team be open to a PR for this?

The root cause looks self-contained: `ChunkOrientedStepBuilder#listener(Object)` scans for the chunk/item annotations (`@BeforeChunk`, `@BeforeRead`, `@BeforeWrite`, …) but not for the step-level `@BeforeStep`/`@AfterStep`, so a POJO declaring only those produces an empty method set and is never registered. `StepBuilderHelper#listener(Object)` already handles them (it adds `BeforeStep.class`/`AfterStep.class` to its scan), so this seems to be an inconsistency introduced by the new builder rather than an intentional change.

If a fix is welcome, I'd add the two missing annotations to the scan and cover it with a regression test based on the reporter's reproducer.


### コメント 2 by fmbenhassine (2026-08-26)

Resolved with fa9ad1bb36c5d9d55e77ba02abf51bf6283a10f3.
