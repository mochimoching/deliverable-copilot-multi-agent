# Fix JsonFileItemWriter to produce valid JSON when append allowed with custom header/footer callback

**Issue番号**: #5432
**状態**: closed | **作成者**: drexhage | **作成日**: 2026-06-19
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5432

## 内容

**Bug description**

When org.springframework.batch.infrastructure.item.json.JsonFileItemWriter is configured with setAppendAllowed(true) and used in multiple runs (open → write → close) against the same target file _with a custom header or footer callback_, the resulting file is not a valid JSON array. So mostly the same as https://github.com/spring-projects/spring-batch/issues/5272 but with custom header and footer callbacks.

**Environment**

Spring Batch 5.2.6, but should be the same for 6.0.4

**Steps to reproduce**

Take the test class from https://github.com/spring-projects/spring-batch/issues/5272 and add the following test case:

```java
    @Test
    void appendAllowedEntriesShouldNotCorruptJsonArray() throws Exception {
        JsonFileItemWriter<String> writer = new JsonFileItemWriter<>(this.resource,
                                                                     new JacksonJsonObjectMarshaller<>());

        writer.setAppendAllowed(true);
        writer.setHeaderCallback(hw -> hw.write("{\"entries\":["));
        writer.setFooterCallback(fw -> fw.write("]}"));

        writer.open(new ExecutionContext());
        writer.close();

        writer.open(new ExecutionContext());
        writer.write(Chunk.of("foo"));
        writer.close();

        writer.open(new ExecutionContext());
        writer.write(Chunk.of("bar"));
        writer.close();
   }
```

This test creates the following invalid `test.json`:

```json
{"entries": "foo",
 "bar"]}
```


**Expected behavior**

I would expect a valid json. Please let me know if this behavior should be supported or not. 

---

To me it looks like the new reopen method is removing this character somehow https://github.com/spring-projects/spring-batch/blob/91a81b6870657210b6eeb7c072958c0a134ed21c/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/json/JsonFileItemWriter.java#L137 . The reopen mechanism is sadly not opt-out if you want to append to an existing file but there seem to be some problems if the file already contains half-finished json (eg in this example because of the header callback but it also applies for other use cases).

## コメント

### コメント 1 by DragonFSKY (2026-06-20)

Hi, I would like to work on this.

I can reproduce the issue on current main. This appears to be related to the append-mode handling in `JsonFileItemWriter#reopen`: when reopening an empty output created with custom header/footer callbacks, the current truncation logic can remove the `[` after the custom header, so the next append writes into an incomplete wrapper.

My plan is to preserve that array start when it is preceded by custom header content, while keeping the existing root-array behavior unchanged. I also have a regression test for this case.

Would this direction work for you? If so, I can open a PR.

### コメント 2 by DragonFSKY (2026-06-20)

I opened #5433 with the proposed fix: https://github.com/spring-projects/spring-batch/pull/5433

### コメント 3 by fmbenhassine (2026-08-26)

Resolved with #5433
