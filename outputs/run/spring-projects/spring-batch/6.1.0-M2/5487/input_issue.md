# Add a builder for ResourcesItemReader with support for specifying resources via a pattern

**Issue番号**: #5487
**状態**: closed | **作成者**: benelog | **作成日**: 2026-08-09
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5487

## 内容

**Expected Behavior**

A builder for `ResourcesItemReader`, consistent with the other readers and writers in the `org.springframework.batch.infrastructure.item.file.builder` package, that also supports specifying the resources with a file pattern:

```java
ResourcesItemReader reader = new ResourcesItemReaderBuilder()
    .filesPattern("/data/inputs/*.csv")
    .name("resourcesReader")
    .build();
```

**Current Behavior**

`ResourcesItemReader` is the only reader in the `org.springframework.batch.infrastructure.item.file` package without a builder. It can only be configured through the default constructor and `setResources(Resource[])`.

Its Javadoc even suggests configuring it with a pattern ("Hint: use a pattern to configure."), which worked out of the box in XML configuration thanks to `ResourceArrayPropertyEditor`. In Java configuration, however, resolving the pattern is left to the user:

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
ResourcesItemReader reader = new ResourcesItemReader();
reader.setResources(resourcePatternResolver.getResources("file:/data/inputs/*.csv"));
reader.setName("resourcesReader");
```

**Context**

This is a companion of #5056, which proposes the same pattern support for `MultiResourceItemReaderBuilder` (PR #5071). The proposed `filesPattern(String)` method follows the same naming and semantics, so the two builders would stay consistent.

I will submit a pull request for this shortly.


## コメント

### コメント 1 by benelog (2026-08-09)

I have submitted a pull request for this: #5488

### コメント 2 by fmbenhassine (2026-09-16)

Thank you for this feature request. I agree on the change, however, similar to #5056 , I would rather keep the builder method agnostic to the resource type and leave the choice of the prefix to the user.

### コメント 3 by fmbenhassine (2026-09-16)

Resolved with #5488 , refined in 930ef884df5362563b1db39353f5f9c7d1057997.
