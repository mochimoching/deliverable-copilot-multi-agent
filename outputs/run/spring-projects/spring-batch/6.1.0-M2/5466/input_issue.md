# Interface listener callbacks are invoked twice when an item handler also has a listener annotation

**Issue番号**: #5466
**状態**: closed | **作成者**: benelog | **作成日**: 2026-07-22
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5466

## 内容

**Bug description**

If an `ItemReader`, `ItemProcessor`, or `ItemWriter` implements a `StepListener` sub-interface (e.g. `ItemProcessListener`) and also has a method annotated with a listener annotation (e.g. `@BeforeStep`), the object is registered as a listener twice, so every interface callback fires twice per item. The annotated method itself fires once; only the interface callbacks are doubled.

`ChunkOrientedStepBuilder#addAsStreamAndListener` has two non-exclusive branches: `instanceof StepListener` adds the raw object, and `StepListenerFactoryBean.isListener(...)` adds a proxy. Since `AbstractListenerFactoryBean#getObject` resolves callbacks **by interface as well as by annotation**, the proxy delegates the same interface callbacks back to the same target.

This is a regression from 5.2.x, where `SimpleStepBuilder#registerAsStreamsAndListeners` used a single `StepListenerFactoryBean.isListener(...)` branch, so the object was registered once. It fails silently: a listener that accumulates state (counters, files) produces doubled results while the job still completes successfully.

**Environment**

Spring Batch 6.0.4 (Spring Boot 4.1.0), Java 17+, no database. Still present on `main`.

**Steps to reproduce**

Run the reproducer below (`./gradlew bootRun`). Two identical jobs run: one processor only implements `ItemProcessListener`, the other is the same processor plus one `@BeforeStep` method.

```text
without a listener annotation = [beforeProcess:1, afterProcess:1, beforeProcess:2, afterProcess:2]
with @BeforeStep added        = [beforeStep, beforeProcess:1, beforeProcess:1, afterProcess:1, afterProcess:1, beforeProcess:2, beforeProcess:2, afterProcess:2, afterProcess:2]
```

`./gradlew test` asserts the same: `callbacksFireOnceWhenOnlyTheInterfaceIsImplemented` passes, `callbacksShouldAlsoFireOnceWhenAListenerAnnotationIsAdded` fails.

**Expected behavior**

Adding an annotated listener method must not change how the interface callbacks are invoked:

```text
with @BeforeStep added        = [beforeStep, beforeProcess:1, afterProcess:1, beforeProcess:2, afterProcess:2]
```

**Minimal Complete Reproducible example**

https://github.com/benelog/spring-batch-practice/tree/main/issue-duplicate-listener

**Suggested fix**

Make the two branches mutually exclusive, as in 5.2.x. `StepListenerFactoryBean.isListener` already returns `true` for interface-only implementations, so the factory branch covers both cases:

```java
if (StepListenerFactoryBean.isListener(itemHandler)) {
    this.stepListeners.add(StepListenerFactoryBean.getListener(itemHandler));
}
else if (itemHandler instanceof StepListener listener) {
    this.stepListeners.add(listener);
}
```

**Related**

- #5451 — `@BeforeStep`/`@AfterStep` ignored by `ChunkOrientedStepBuilder#listener(Object)`: different code path, same class.
- #2077 (BATCH-1493) — the same "registered twice, invoked twice" symptom via manual registration, fixed in 2.x.


## コメント

### コメント 1 by n-dlms (2026-08-04)

I investigated this issue. The root cause is in `ChunkOrientedStepBuilder#addAsStreamAndListener`: the `instanceof StepListener` branch and the `StepListenerFactoryBean.isListener` branch are not mutually exclusive. When an annotation is present, `StepListenerFactoryBean.getListener` returns a proxy (a different instance than the raw object), so both the raw object and the proxy are registered, causing interface callbacks to fire twice.

I have prepared a fix that makes the branches mutually exclusive (factory branch first, falling back to `instanceof StepListener`) and added two regression tests to `ChunkOrientedStepTests`. Opening a PR shortly.
