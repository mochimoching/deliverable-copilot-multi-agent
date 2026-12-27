# `FlatFileItemReaderBuilder.addComment()` throws `UnsupportedOperationException` after `comments(...)`

**Issue番号**: #5520
**状態**: closed | **作成者**: hunseonglee | **作成日**: 2026-09-03
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5520

## 内容

**Bug description**
`FlatFileItemReaderBuilder.comments(String...)` stores the fixed-size list returned by `Arrays.asList`:

```java
public FlatFileItemReaderBuilder<T> comments(String... comments) {
    this.comments = Arrays.asList(comments);
    return this;
}
```

A subsequent `addComment(String)` calls `List.add` on that list and throws `UnsupportedOperationException`, although both methods are documented to compose ("Add a string to the list of Strings that indicate commented lines").

**Environment**
Spring Batch `main` at `cb69762` (6.0.x), also present in 5.x. JDK 21.

**Steps to reproduce**
```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
    .resource(resource)
    .comments("@")
    .addComment("+")   // UnsupportedOperationException at AbstractList.add
    ...
```

**Expected behavior**
`comments(...)` stores a mutable list (matching how the field default is initialized), so `addComment(...)` can be used afterwards. I will submit a PR with a fix and a test.
