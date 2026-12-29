# Wrong example in `Registering ItemStream with a Step`

**Issue番号**: #5429
**状態**: closed | **作成者**: djechelon | **作成日**: 2026-06-12
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5429

## 内容

This is a **documentation-only** issue.

After reading `Registering ItemStream with a Step` at https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/registering-item-streams.html, I see that the provided example is IMO wrong.

The code example shows that implementor _must_ register `fileWriterItem1()` and `fileWriterItem2()` as `.stream` because, quoted

> In the preceding example, the CompositeItemWriter is not an ItemStream, but both of its delegates are

This looks inherently wrong with the actual implementation of [CompositeItemWriter](https://github.com/spring-projects/spring-batch/blob/d8447d8bc2de4d44113ad789236e68c065af3f91/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/CompositeItemWriter.java#L44) that indeed extends `ItemStreamWriter<T>`.

See also #2043, #1419 (actually a duplicate of this, cannot be reopened), #2740.


The article is indeed correct in highlighting that one must register a listener with `.stream()` explicitly when the handler is not detected as an `ItemStream` itself, but I couldn't find a viable example to contribute.

## コメント

### コメント 1 by HyunWoo9930 (2026-06-17)

Hi, I'd like to work on this.
As noted, CompositeItemWriter implements ItemStreamWriter (so it is an ItemStream) and already propagates open/update/close to its delegates, so the current example is misleading — the delegates don't actually need to be registered manually here.
A minimal fix that still illustrates the intended concept (indirect streams that are not auto-detected must be registered explicitly) is to switch the example to ClassifierCompositeItemWriter, which implements only ItemWriter (not ItemStream) and does not manage its delegates' lifecycle. In that case the delegate writers genuinely must be registered via .stream().
Would this direction work for you? If so, I'll open a PR updating both the Java and XML examples on that page.

### コメント 2 by HyunWoo9930 (2026-06-17)

Opened a PR:https://github.com/spring-projects/spring-batch/pull/5431

### コメント 3 by fmbenhassine (2026-08-26)

@djechelon Good catch! Thank you for reporting this issue.

Switching the example to `ClassifierCompositeItemWriter` as suggested by @HyunWoo9930 makes the text and sample coherent.
