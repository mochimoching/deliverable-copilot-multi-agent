# Reference documentation's tracing example registers a handler that creates no spans and fails the job

**Issue番号**: #5475
**状態**: closed | **作成者**: benelog | **作成日**: 2026-08-03
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5475

## 内容

**Bug description**

The [Tracing section](https://docs.spring.io/spring-batch/reference/spring-batch-observability/micrometer.html#tracing) of the reference documentation says to register an `ObservationHandler` "that supports tracing, such as `TracingAwareMeterObservationHandler`", and shows that handler as the only example.

That handler does not create spans. Its javadoc describes it as "a handler that can wrap another one and makes the tracing data available for it (e.g.: exemplars)". Registering it alone, exactly as documented, creates no spans and throws when the job observation is stopped.

**Environment**

Spring Batch 6.0.4 (the same text is in `main`), Micrometer Tracing 1.6.6 with the OpenTelemetry bridge, OpenTelemetry SDK 1.54.1, Java 21. No Spring Boot, since the documented configuration is a manual one, and no database: the job runs on a `ResourcelessJobRepository`.

**Steps to reproduce**

Configure the registry as documented and run any job:

```java
ObservationRegistry observationRegistry = ObservationRegistry.create();
observationRegistry.observationConfig()
        .observationHandler(new TracingAwareMeterObservationHandler<>(
                new DefaultMeterObservationHandler(meterRegistry), tracer));
```

The job and its steps are built with `.observationRegistry(observationRegistry)`, and spans are collected with the OpenTelemetry SDK `InMemorySpanExporter`. No span is created, and the exception thrown when the job observation is stopped propagates out of `JobLauncher.run()`:

```
java.lang.IllegalArgumentException: Context does not have an entry for key
  [class io.micrometer.tracing.handler.TracingObservationHandler$TracingContext]
	at io.micrometer.tracing.handler.TracingAwareMeterObservationHandler.onStop(TracingAwareMeterObservationHandler.java:78)
	at org.springframework.batch.core.job.AbstractJob.stopObservation(AbstractJob.java:370)
```

**Expected behavior**

What the same section promises: "a trace for each job execution and a span for each step execution".

**Minimal Complete Reproducible example**

https://github.com/benelog/spring-batch-practice/tree/main/issue-tracing-handler

Two tasklet steps, no Spring Boot. `./gradlew run` runs the same job with the documented handler, with a tracing handler and with both. `./gradlew test` asserts all three: it fails only on the documented one.

**Cause**

`TracingAwareMeterObservationHandler.onStop()` requires a `TracingContext`, which only a `TracingObservationHandler` implementation puts into the observation context. It is a decorator, usable only alongside a span-producing handler. Boot gets this right: `TracingAndMeterObservationHandlerGroup.registerMembers()` registers the `TracingObservationHandler` beans and only wraps `MeterObservationHandler` instances. So this affects the manual configuration shown in the documentation.

**Suggested fix**

Either register a span-producing handler:

```java
observationRegistry.observationConfig()
        .observationHandler(new DefaultTracingObservationHandler(tracer));
```

or, if the example was meant to cover metrics and tracing together (the metrics section right above registers a `DefaultMeterObservationHandler` on a bean of the same name), register both:

```java
observationRegistry.observationConfig()
        .observationHandler(new DefaultTracingObservationHandler(tracer))
        .observationHandler(new TracingAwareMeterObservationHandler<>(
                new DefaultMeterObservationHandler(meterRegistry), tracer));
```

The reproducer covers both: 3 spans with the first, 3 spans and 6 `spring.batch.*` meters with the second. The sentence above the snippet needs to change as well. I am happy to submit a PR for whichever the team prefers.

The example was introduced in 6.0 (commit ef1de538, "Remove usage of Micrometer's global static meter registry", #4968); the 5.x documentation had no handler example.


## コメント

### コメント 1 by benelog (2026-08-03)

Submitted a PR for the second option (registering both handlers): #5476
