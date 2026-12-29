# Inconsistent JobParameter type handling between storage and retrieval in Spring Batch 6.x

**Issue番号**: #5455
**状態**: closed | **作成者**: kartee161990 | **作成日**: 2026-07-09
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5455

## 内容

## Spring Batch 6.0.4 - Inconsistent Job Parameter Serialization/Deserialization (`ClassNotFoundException: long`)

### Description

In Spring Batch 6.x, there appears to be an inconsistency between how job parameters are persisted by the `JobRepository` and how they are deserialized when retrieving job executions.

During application startup, the application queries the latest job execution through:

```java
JobRepository#getLastJobExecution(...)
```

While reading job parameters from `BATCH_JOB_EXECUTION_PARAMS`, Spring Batch fails with the following exception.

### Stack Trace

```text
Caused by: java.lang.RuntimeException: java.lang.ClassNotFoundException: long
    at org.springframework.batch.core.repository.dao.jdbc.JdbcJobExecutionDao.getJobParameters(...)
```

The relevant Spring Batch 6.0.4 code is:

```java
parameterType = Class.forName(rs.getString("PARAMETER_TYPE"));
```

When the database contains:

```text
PARAMETER_TYPE = long
```

Spring Batch executes:

```java
Class.forName("long")
```

which results in:

```text
java.lang.ClassNotFoundException: long
```

### Database Data

Table: `BATCH_JOB_EXECUTION_PARAMS`

```text
JOB_EXECUTION_ID | PARAMETER_NAME | PARAMETER_TYPE | PARAMETER_VALUE
------------------------------------------------------------------
60647            | timestamp      | long           | 1783593900136
60648            | timestamp      | long           | ...
60649            | timestamp      | long           | ...
60650            | timestamp      | long           | ...
```

These entries were created after the migration to Spring Batch 6.0.4.

### Important Observation

The values are written by Spring Batch itself.

The job is launched with:

```kotlin
JobParametersBuilder()
    .addJobParameter(
        "timestamp",
        System.currentTimeMillis(),
        Long::class.java
    )
    .toJobParameters()
```

Debugging shows:

```text
JobParameter{
    name='timestamp',
    value=1783595250009,
    type=long,
    identifying=true
}
```

This indicates that Spring Batch is persisting the parameter type as:

```text
long
```

### Expected Behaviour

One of the following should happen:

#### Option 1

Persist the fully qualified Java type:

```text
PARAMETER_TYPE = java.lang.Long
```

and later resolve it with:

```java
Class.forName("java.lang.Long")
```

#### Option 2

Continue persisting:

```text
PARAMETER_TYPE = long
```

but correctly deserialize primitive type names.

### Actual Behaviour

Spring Batch writes:

```text
PARAMETER_TYPE = long
```

but later attempts:

```java
Class.forName("long")
```

which fails with:

```text
java.lang.ClassNotFoundException: long
```

### Impact

Application startup fails whenever code reads the latest job execution, for example:

```kotlin
jobRepository
    .getLastJobInstance(jobName)
    ?.let(jobRepository::getLastJobExecution)
```

The failure occurs while reconstructing `JobParameters` from `BATCH_JOB_EXECUTION_PARAMS`.

### Environment

```text
Spring Batch 6.0.4
Oracle Database
```

Configuration:

```kotlin
@Configuration
class BatchInfrastructureConfig : JdbcDefaultBatchConfiguration()
```

### Notes

This does not appear to be limited to metadata created by older Spring Batch versions.

The failing rows were created by Spring Batch 6.0.4 itself and contain:

```text
PARAMETER_TYPE = long
```

which Spring Batch later fails to deserialize.

## コメント

### コメント 1 by quaff (2026-07-10)

@kartee161990 Could you verify #5456?

### コメント 2 by kartee161990 (2026-07-10)

@quaff Thanks for the quick response.

Yes, this appears to be the same issue I'm facing.

I traced the failure to `JdbcJobExecutionDao#getJobParameters` in Spring Batch 6.0.4. The exception occurs when Spring Batch reads job parameters from `BATCH_JOB_EXECUTION_PARAMS` and executes:

    Class.forName(rs.getString("PARAMETER_TYPE"))

For the affected rows, `PARAMETER_TYPE` contains:

    long

which results in:

    java.lang.ClassNotFoundException: long

I also verified that newly created Spring Batch 6.0.4 executions are persisted with:

    PARAMETER_TYPE = long

Based on my investigation, replacing `Class.forName(...)` with `ClassUtils.forName(..., null)` would resolve the issue in my environment as well.

Thanks for looking into this.

### コメント 3 by kartee161990 (2026-07-10)

@quaff just curious, does this fix target the 6.0.x line as well, or only newer versions?

### コメント 4 by quaff (2026-07-10)

> [@quaff](https://github.com/quaff) just curious, does this fix target the 6.0.x line as well, or only newer versions?

I'm not maintainer, @fmbenhassine is.

### コメント 5 by seonwooj0810 (2026-07-14)

Would the team be open to a PR for this?

The mismatch looks self-contained and reproducible: in `JdbcJobExecutionDao`, `insertParameter` persists the parameter type with `type.getName()` (line ~415), so a primitive-typed `JobParameter` (e.g. `long.class`) is stored as `"long"`. On read, `getJobParameters` resolves it with `Class.forName(rs.getString("PARAMETER_TYPE"))` (line ~432), and `Class.forName("long")` throws `ClassNotFoundException` because primitive type names aren't loadable that way — which surfaces as the `RuntimeException: java.lang.ClassNotFoundException: long` on `getLastJobExecution(...)`.

A minimal fix would be to resolve the type with `org.springframework.util.ClassUtils.forName(name, classLoader)`, which handles primitive names (`long`, `int`, `boolean`, …) as well as regular classes, instead of `Class.forName`. I'd be happy to open a PR with a regression test round-tripping a primitive-typed job parameter if that approach sounds acceptable.


### コメント 6 by quaff (2026-07-14)

> Would the team be open to a PR for this?

@seonwooj0810 There is an PR #5456 already posted in comment https://github.com/spring-projects/spring-batch/issues/5455#issuecomment-4931043385



### コメント 7 by fmbenhassine (2026-08-26)

@kartee161990 Thank you for reporting this valid issue.

> just curious, does this fix target the 6.0.x line as well, or only newer versions?

Yes, the fix will be available in the upcoming v6.0.6.
