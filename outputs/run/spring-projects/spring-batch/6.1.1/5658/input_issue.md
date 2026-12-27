# KafkaItemReader commits offsets of polled records that have not been returned

**Issue番号**: #5658
**状態**: closed | **作成者**: COBI-98 | **作成日**: 2026-11-09
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5658

## 内容

**Bug description**

`KafkaItemReader` buffers the records returned by `poll()` and returns them one at a time from `read()`. In `update()`, it calls the no-argument `KafkaConsumer.commitSync()`, which commits the consumer positions advanced by polling. If an update occurs while records remain buffered, the committed offsets can advance beyond the records the reader has returned. This can happen when a chunk contains fewer records than a poll returns.

A later execution that starts from Kafka's committed group offsets through `setPartitionOffsets(new HashMap<>())`, as documented, then skips those buffered records. This also affects a new JobInstance with `saveState=true`, since it has no previous ExecutionContext checkpoint. Restarting the same JobInstance with a saved ExecutionContext checkpoint resumed correctly in my reproduction because that checkpoint takes precedence over Kafka's committed offsets.

The reproduction below explicitly sets `enable.auto.commit=false` to isolate the commit made by `update()`. Leaving automatic commits enabled can independently advance the stored offsets, including during `close()`; disabling them alone does not prevent this problem.

**Environment**

Spring Batch `main` at `84bc35860` (6.1.0-SNAPSHOT), Java 25.0.4.1, Kafka broker 4.0.0 (Testcontainers `apache/kafka:4.0.0`), kafka-clients 4.4.0. The same no-argument commit call is present in `v6.0.5` and `v6.1.0-M1` (source comparison only). No database is needed for this reader-level reproduction.

**Steps to reproduce**

1. Use a fresh single-partition topic and produce 5 records, with offsets 0 through 4. Use a consumer group with no committed offset for this topic.
2. Create a `KafkaItemReader` with `enable.auto.commit=false` and `max.poll.records=5`. Leave its initial partition offsets at the default (start at 0). Open it, read 2 records and call `update()` while the remaining records are buffered.
3. Close the reader and inspect the committed group offset. To observe the effect on a later execution, open a new reader with the same group and an empty partition offsets map.

The committed offset is 5 instead of 2, and the new reader starts at offset 5, skipping `val2`, `val3` and `val4`.

**Expected behavior**

While polled records remain buffered, `update()` should commit only the offsets following records returned by the reader: offset 2 in this example. It should not advance a partition past records that are still buffered. Once all records from the current session's poll have been returned, including after an empty poll, preserving the consumer positions should remain supported so that a later execution can resume from those positions.

**Minimal Complete Reproducible example**

The following test can be added to the existing `KafkaItemReaderIntegrationTests` on the revision above. Add `new NewTopic("topic7", 1, (short) 1)` to `setUpTopics()` and an import for `org.apache.kafka.clients.consumer.ConsumerConfig`. It reuses the class's existing Kafka container, producer and assertions. Docker is required.

```java
@Test
void testUpdateCommitsOnlyReturnedRecords() throws Exception {
	for (int i = 0; i < 5; i++) {
		this.template.send("topic7", "val" + i).get();
	}
	Properties properties = new Properties();
	properties.putAll(this.consumerProperties);
	properties.setProperty(ConsumerConfig.ENABLE_AUTO_COMMIT_CONFIG, "false");
	properties.setProperty(ConsumerConfig.MAX_POLL_RECORDS_CONFIG, "5");
	this.reader = new KafkaItemReader<>(properties, "topic7", 0);
	this.reader.setPollTimeout(Duration.ofSeconds(1));
	this.reader.open(new ExecutionContext());
	assertThat(this.reader.read(), is("val0"));
	assertThat(this.reader.read(), is("val1"));
	this.reader.update(new ExecutionContext());
	this.reader.close();
	assertEquals(2, KafkaTestUtils.getCurrentOffset(kafka.getBootstrapServers(), "1", "topic7", 0).offset());
}
```

The corresponding partial-poll regression test failed on the unmodified revision with `expected: <2> but was: <5>`. The example above is a shortened version of that test.

Run this test explicitly, since integration tests are excluded from the default unit-test run:

```shell
./mvnw -nsu -pl spring-batch-infrastructure -am test -Dtest=KafkaItemReaderIntegrationTests#testUpdateCommitsOnlyReturnedRecords -Dsurefire.failIfNoSpecifiedTests=false
```

I have a fix ready that commits only the offsets following the returned records while polled records remain buffered, and keeps committing the consumer positions once all polled records have been returned, so that an execution returning no record keeps its starting position with `auto.offset.reset=latest`. It also documents that automatic commits must be disabled. I'd be happy to submit a PR.

