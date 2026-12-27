# KafkaItemWriter retains failed send futures across writes

**Issue番号**: #5661
**状態**: closed | **作成者**: COBI-98 | **作成日**: 2026-11-11
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5661

## 内容

**Bug description**

`KafkaItemWriter` collects the futures returned by `KafkaTemplate` in an instance field and clears that list at the end of `flush()`, after waiting for each future. If anything throws before that point, the list is not cleared:

- waiting for a send future throws an exception or times out,
- `KafkaTemplate.flush()` throws, or
- a send throws synchronously after earlier sends in the same chunk have added futures to the list, so `flush()` is never called.

The next `write()` on the same writer instance checks the leftover futures before checking its own. A failed future from an earlier call can make the new call fail even when all of its own sends succeed. The list can also grow as subsequent calls add futures without clearing it.

A fault-tolerant step reuses the writer when retrying a chunk or scanning individual items after a write failure. A leftover failed future can exhaust retries after the original send problem has cleared, or cause otherwise valid items to be counted as skipped.

**Environment**

Spring Batch `main` at `84bc35860` (6.1.0-SNAPSHOT), Java 25.0.4.1, Spring Kafka 4.2.0-SNAPSHOT, and Kafka client 4.4.0. The same cleanup pattern is present in `v6.0.5` and `v5.2.4` (source comparison only). The unit test below needs neither a database nor a Kafka broker.

**Steps to reproduce**

1. Create a `KafkaItemWriter` and call `write()` with a chunk for which one send future completes exceptionally. The call throws `ExecutionException`, as expected.
2. Call `write()` again on the same instance with a chunk whose sends all succeed.

The second call throws an `ExecutionException` caused by the first call's failed send.

I also reproduced this in a chunk-oriented step with six items and a chunk size of three:

- **Skip:** With `skip(ExecutionException.class)` and `skipLimit(10)`, only `i3` fails to send. The step completes with `read=6`, `write=0`, and `skip=6`, even though the sends for the other five items were acknowledged.
- **Retry:** With `retryLimit(3)`, the send of `i2` fails once. Subsequent sends succeed, but the step still fails with `write=0`.

These counts are from a scratch reproduction. I observed the same step outcomes against a Kafka 4.0.0 broker using a record larger than the topic's `max.message.bytes`. In the broker retry scenario, I raised that limit after the first failure so that the retry could send the record successfully.

**Expected behavior**

A failed `write()` should not leave futures for the next `write()` to check. In these scenarios, the skip step should complete with `write=5` and `skip=1`, and the retry step should complete with `write=6`.

In a non-transactional write, records already sent before a failure can be sent again during a retry or skip scan. Preventing those duplicates is outside the scope of this report.

**Minimal Complete Reproducible example**

The following test can be added to the existing `KafkaItemWriterTests` on the revision above (add an import for `java.util.concurrent.ExecutionException`). It fails on the second `write()`:

```java
@Test
void testWriteDoesNotRethrowPreviousAsyncFailure() throws Exception {
	when(this.kafkaTemplate.sendDefault("a", "a"))
		.thenReturn(CompletableFuture.failedFuture(new RuntimeException("send failed")));
	when(this.kafkaTemplate.sendDefault("b", "b")).thenReturn(CompletableFuture.completedFuture(null));

	assertThrows(ExecutionException.class, () -> this.writer.write(Chunk.of("a")));
	assertDoesNotThrow(() -> this.writer.write(Chunk.of("b")));
}
```

Run the test from the repository root with JDK 25:

```shell
./mvnw -nsu -pl spring-batch-infrastructure -Dtest=KafkaItemWriterTests#testWriteDoesNotRethrowPreviousAsyncFailure test
```

I have a fix and regression tests ready and would be happy to submit a pull request.
