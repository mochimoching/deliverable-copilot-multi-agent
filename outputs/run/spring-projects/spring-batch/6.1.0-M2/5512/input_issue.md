# Inconsistent builder method name: MultiResourceItemReaderBuilder.setStrict()

**Issue番号**: #5512
**状態**: closed | **作成者**: noojung | **作成日**: 2026-09-01
**ラベル**: in: infrastructure, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5512

## 内容

`MultiResourceItemReaderBuilder` exposes its strict-mode toggle as `setStrict(boolean)`:
```java
public MultiResourceItemReaderBuilder<T> setStrict(boolean strict) {
	this.strict = strict;
	return this;
}
```

However, almost every other builder in Spring Batch (e.g., FlatFileItemReaderBuilder, StaxEventItemReaderBuilder, JsonItemReaderBuilder) uses the fluent `strict(boolean)` naming convention without the set prefix.

This appears to be an inconsistency in the builder API design.

This is my propsal:
- Add strict(boolean) to MultiResourceItemReaderBuilder to align with the rest of the builder APIs.
- Deprecate setStrict(boolean) for backward compatibility.
