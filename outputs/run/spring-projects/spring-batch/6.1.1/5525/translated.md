*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:59:15に生成されました）*

# @Nullable アノテーションの配置を Spring のコードスタイルに合わせる

**Issue番号**: #5525
**状態**: closed | **作成者**: acktsap | **作成日**: 2026-09-06
**ラベル**: type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5525

## 内容

Spring Batch は、null 安全性のために JSpecify のアノテーションを使用しています。

一部の `@Nullable` アノテーションは、Spring Framework のリファレンスドキュメントで推奨されているような、アノテーション対象の型の直前という位置に配置されていません。

現在の `main` ブランチからの例：

- [`@Nullable public static Duration`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/observability/BatchMetrics.java#L56)
- [`private @Nullable final String`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-integration/src/main/java/org/springframework/batch/integration/chunk/ChunkResponse.java#L43)
- [`@Nullable default JobInstance`](https://github.com/spring-projects/spring-batch/blob/cb697621046561eea0b9f07d85b718e3846519b0/spring-batch-core/src/main/java/org/springframework/batch/core/repository/JobRepository.java#L105)

推奨される配置は次のとおりです：

```java
public static @Nullable Duration calculateDuration(...);

private final @Nullable String message;

default @Nullable JobInstance getJobInstance(...);
```

参照: https://github.com/spring-projects/spring-framework/wiki/Code-Style#null-safety-of-apis-and-fields
