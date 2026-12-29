# Default reader/writer name to the bean name

**Issue番号**: #5149
**状態**: closed | **作成者**: joshlong | **作成日**: 2025-12-08
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5149

## 内容

now that Spring Batch is not tied to any persistence mechanism and now that the default is actually resourceless, could we provide some sensible defaults for the names? 

for example, StepBuilder and JobBuilder can both be used without specifying a name (I love this!) but some of the builders like FlatFileItemBuilder can not. 

```
Caused by: org.springframework.beans.BeanInstantiationException: Failed to instantiate [org.springframework.batch.infrastructure.item.file.FlatFileItemReader]: Factory method 'reader' threw exception with message: A name is required when saveState is set to true.
```

if we dropped the assertion in the builder and then had the produced FlatFileItemReader implement BeanNameAware so that if the name is not explicitly provided we can default it to the bean name, it would be nice. people could provide their own names, but get a sensible default otherwise.

## コメント

### コメント 1 by therepanic (2025-12-09)

Hi, Josh @joshlong. I liked this idea. We don't always want to specify the name in the builder, and this is a clever way to improve the situation. I've roughly put together a patch for this. PTAL

### コメント 2 by fmbenhassine (2026-09-16)

Looking into this, I found that the mechanism already exists: `ItemStreamSupport` (the common ancestor of every `ItemStreamReader`/`ItemStreamWriter` in the framework) already implements `BeanNameAware` which defaults the name to the short class name in its constructor and overrides that default with the Spring bean name in `setBeanName(String)` (added in 6.0). So every reader/writer already has a sensible default name once it's exposed as a Spring bean. 

> if we dropped the assertion in the builder

This is indeed the actual gap, and is narrower than it looks: several builders (not the components themselves) add their own, stricter, redundant check `Assert.hasText(name, "A name is required when saveState is set to true")` using the builder's local `name` field, which is `null` unless you call `.name(...)`. That check fires before the reader/writer is even constructed, so it never gets a chance to be defaulted by `ItemStreamSupport`/ bean-name.

The correct fix is simply to remove that redundant assertion from the affected builders, no new interface implementations needed anywhere.
