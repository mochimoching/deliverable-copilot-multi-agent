# Misleading logs in scan mode without retries

**Issue番号**: #5527
**状態**: closed | **作成者**: se-meiser | **作成日**: 2026-09-07
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5527

## 内容

**Bug description**

When an application uses a dedicated exception as control flow to skip an item, the exception is accepted by the
configured skip policy and the `SkipListener` is invoked exactly once. The job completes successfully.

The logging differs between the deprecated `TaskletStep`/`FaultTolerantChunkProcessor` path and the current
`ChunkOrientedStep` path:

- The deprecated path logs the corresponding scan transition at `DEBUG` without an exception argument. This is
  effectively invisible with normal production logging.
- `ChunkOrientedStep` logs the same expected control-flow transition at `INFO` and attaches a `RetryException`:

  ```java
  if (this.faultTolerant && exception instanceof RetryException retryException
          && this.skipPolicy.shouldSkip(retryException.getCause(), -1)) {
      logger.info("Retry exhausted, entering scan mode for next transaction", retryException);
      // ...
  }
  ```

- The rollback path also logs an unconditional `ERROR`:

  ```java
  catch (Exception e) {
      logger.error("Rolling back chunk transaction", e);
      status.setRollbackOnly();
      // ...
  }
  ```

The wording `Retry exhausted` is misleading when no `.retryable(...)` exception is configured. In this case, the
default retry policy performs zero retries. The message means only that the write failed and the skip policy accepted
the exception. The rollback is also an expected part of the skip/scan flow, not an application failure.

**Environment**

- Spring Batch: `6.0.5`
- Spring Boot: `4.1.1`
- Java: `17+` (the attached project was run with Java `25`)
- Build tool: Maven `3+`
- Database: none; the reproducer uses `ResourcelessJobRepository` and
  `ResourcelessTransactionManager`
- Logging: Spring Boot starter logging with SLF4J and Logback
- Operating system: macOS (the behavior is not expected to be OS-specific)

**Steps to reproduce**

1. Download and extract the attached ZIP.
2. Change into the extracted project directory.
3. Run:

   ```shell
   mvn clean spring-boot:run -Dspring-boot.run.arguments=--spring.main.web-application-type=none
   ```

4. Observe the logs for both `taskletJob` and `chunkOrientedJob`.

The application configures a writer that throws `DeliberateSkipException` for one item, configures that exception as
skippable, and does not configure any retryable exception. The `SkipListener` logs one application-level skip
message, and both jobs finish with `COMPLETED`.

The `chunkOrientedJob` output includes messages equivalent to:

```text
INFO  ... ChunkOrientedStep - Retry exhausted, entering scan mode for next transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
ERROR ... ChunkOrientedStep - Rolling back chunk transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
INFO  ... ChunkOrientedStep - Rollback complete, scan will execute in next transaction
INFO  ... ChunkOrientedStep - Executing scan in new transaction after rollback
```

The `taskletJob` uses the deprecated chunk-builder overload and produces the corresponding scan transition without the
same `INFO` message and exception stack trace.

**Expected behavior**

An expected skip/scan transition should not emit misleading `INFO` and `ERROR` messages with exception stack traces
when no retry is configured and the job completes successfully. The diagnostic logging should reflect that this is an
accepted skip and expected rollback, rather than an exhausted retry or application failure.

In particular:

- When no retryable exception is configured, the scan transition should not be described as `Retry exhausted`.
- An exception accepted by the skip policy should not produce an unconditional `ERROR` log merely because the chunk
  transaction is rolled back as part of the expected skip/scan algorithm.
- This diagnostic logging differs from the legacy `FaultTolerantChunkProcessor` path and is not described in the
  Spring Batch 6 reference documentation or migration guide.
- The expected skip/scan transition should either be logged at an appropriate lower level without the internal
  `RetryException`, or use wording that accurately describes the accepted skip and expected transaction rollback.

The job should continue to invoke the `SkipListener` once and complete successfully, as it does in this reproducer.

**Minimal Complete Reproducible example**

The attached ZIP contains a complete Maven Spring Boot application. It contains:

- `pom.xml` with `spring-boot-starter-batch` and Spring Batch `6.0.5` resolved by Spring Boot dependency management.
- `src/main/java/com/example/batch/SkipLoggingReproducerApplication.java` with both execution paths.
- An in-memory, database-free setup using `ResourcelessJobRepository`.
- A writer that throws a dedicated exception for one item.
- A skip policy and `SkipListener` that demonstrate that the item is skipped successfully.

The project was verified with:

```shell
mvn clean verify
```

Both jobs complete with status `COMPLETED`; the issue is the misleading and inconsistent logging during the expected
skip/scan transition, not a failed job.

[spring-batch-skip-logging-reproducer.zip](https://github.com/user-attachments/files/31918730/spring-batch-skip-logging-reproducer.zip)

## コメント

### コメント 1 by seanxuu (2026-09-09)

I would like to work on this issue.

I plan to reproduce the skip/scan path for a non-retryable exception, add focused assertions for the expected log level and message, and keep the successful skip behavior and single SkipListener invocation unchanged. I will then adjust only the misleading diagnostic logging and run the relevant Spring Batch tests plus the project build.

The issue currently has no assignee, contributor claim, linked PR, commit, branch, or timeline duplicate signal. Please let me know if this direction fits the project before I proceed.

### コメント 2 by seanxuu (2026-09-09)

I opened draft PR #5530 for this issue: https://github.com/spring-projects/spring-batch/pull/5530

It narrows expected skip/scan rollback logging to DEBUG, replaces the misleading retry-exhaustion message, and adds a regression assertion for the emitted log events.

### コメント 3 by fmbenhassine (2026-09-30)

This is a valid issue, thank you for raising it!

There is indeed a difference with v5. I think log levels should be reviewed in that part of the framework.

I will plan the fix for the next release.
