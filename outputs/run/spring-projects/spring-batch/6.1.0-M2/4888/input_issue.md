# Add compile-time safety for mutually exclusive builder methods

**Issue番号**: #4888
**状態**: closed | **作成者**: patbaumgartner | **作成日**: 2025-06-13
**ラベル**: in: infrastructure, type: feature, type: enhancement, api: breaking-change
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4888

## 内容

Having a custom DSL (builder) for `FlatFileItemReaderBuilder` to prevent using `targetType()` and `fieldSetMapper()` at the same time. This should provide compile-time feedback for this breaking change. 

To make things more consistent, one should also adjust the `JdbcBatchItemWriterBuilder`. This would affect `collumnMapped()` and `beanMapped()`.

**Expected Behavior**

The following code snippet should not compile.

```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
			.resource(getResource("1;2;3"))
			.lineTokenizer(line -> new DefaultFieldSet(line.split(";")))
			.targetType(Foo.class)
			.fieldSetMapper(fieldSet -> new Foo());
```

**Current Behavior**

Currently, an `IllegalStateException` is thrown at runtime.

## コメント

### コメント 1 by HyunsangHan (2025-06-15)

I believe it is a very good point.

Regarding the issue with `FlatFileItemReaderBuilder`, I’d like to ask for your thoughts on a possible direction.

Currently, `targetType()` and `fieldSetMapper()` can both be called on the same builder instance, which may lead to runtime errors. To prevent this, I’m considering using a step builder pattern where:

- After calling `targetType()`, `fieldSetMapper()` becomes inaccessible (and vice versa).
- This would be achieved by defining separate interfaces to represent different builder states.
- Deprecation period would be needed for `targetType()` and `fieldSetMapper()` of `FlatFileItemReaderBuilder`.

Would this direction make sense?

### コメント 2 by snowykte0426 (2025-07-24)

 Hi! I've created PR #4929 to address this issue using a stage-based DSL
  pattern that prevents using `targetType()` and `fieldSetMapper()`
  simultaneously.

### コメント 3 by fmbenhassine (2026-09-17)

This is a valid issue, thank you for raising it! 

`targetType()`/`fieldSetMapper()` (and similarly `columnMapped()`/`beanMapped()` on `JdbcBatchItemWriterBuilder`, as you noted) are mutually exclusive but only enforced via `Assert.state` at `build()` time, which is a real anti-pattern. The same issue also exists in `FlatFileItemWriterBuilder` (delimited()/formatted()).

PR #4929 fixes `FlatFileItemReaderBuilder` using a staged DSL for compile-time safety. I'll follow up with commits applying the same approach to `FlatFileItemWriterBuilder` and `JdbcBatchItemWriterBuilder`.
