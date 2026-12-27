# Align `@Nullable` annotation placement with Spring code style

**Issue番号**: #5525
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-09-06
**ラベル**: type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5525

## 内容

Spring Batch uses JSpecify annotations for null safety.

Some `@Nullable` annotations are not placed immediately before the annotated type, as recommended by the Spring Framework reference documentation.

Examples from the current `main` branch:

- [`@Nullable public static Duration`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/observability/BatchMetrics.java#L56)
- [`private @Nullable final String`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-integration/src/main/java/org/springframework/batch/integration/chunk/ChunkResponse.java#L43)
- [`@Nullable default JobInstance`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/repository/JobRepository.java#L105)

The recommended placement is:

```java
public static @Nullable Duration calculateDuration(...);

private final @Nullable String message;

default @Nullable JobInstance getJobInstance(...);
```

see also: https://github.com/spring-projects/spring-framework/wiki/Code-Style#null-safety-of-apis-and-fields
