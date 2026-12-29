# Move async processing APIs to spring-batch-core

**Issue番号**: #5185
**状態**: closed | **作成者**: KMGeon | **作成日**: 2025-12-27
**ラベル**: in: core, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5185

## 内容

Hello, I've been studying the new Local Chunking feature added in Spring Batch 6.0, and I'm curious about why this feature is located in spring-batch-integration rather than spring-batch-core.

## Definition of Integration

According to the [[Spring Batch Integration documentation](https://docs.spring.io/spring-batch/reference/spring-batch-integration.html)]

> "Many users of Spring Batch may encounter requirements that are outside the scope of Spring Batch but that may be efficiently and concisely implemented by using Spring Integration."

In other words, the spring-batch-integration module is intended to implement requirements that are outside the scope of Spring Batch by leveraging Spring Integration (external messaging systems).

The key features in this module include:
* **Remote Chunking**: Delegating chunk processing to remote workers via message queues (RabbitMQ, Kafka, etc.)
* **Remote Partitioning**: Executing partitions on external nodes
* **Spring Integration integration**: Message-based Job execution, event handling, etc.

All of these deal with integration with external systems (message brokers, remote nodes).

## Characteristics of Local Chunking 

Local Chunking, introduced in [[#5021](https://github.com/spring-projects/spring-batch/issues/5021)]

> "The idea is to introduce an item writer similar to ChunkMessageChannelItemWriter, but instead of sending chunk requests over the wire to remote workers, it would submit them to local worker threads from a task executor."

Key characteristics:
* Operates within a single JVM
* Uses TaskExecutor (thread pool) to delegate chunks to local worker threads
* No dependency on external systems (message brokers, remote nodes)
* TaskExecutor is a basic Spring Framework component, unrelated to Spring Integration

## Question

Local Chunking:
* Does not require integration with external systems
* Has no dependency on Spring Integration
* Only uses TaskExecutor, which is already used in spring-batch-core for Multi-threaded Step, etc.

**So why is this feature located in spring-batch-integration rather than spring-batch-core?**

The item-level concurrency introduced in [[#4955](https://github.com/spring-projects/spring-batch/issues/4955)](ChunkOrientedStep's `processChunkConcurrently`) is in spring-batch-core, but Local Chunking (chunk-level concurrency), which similarly only uses TaskExecutor, is in spring-batch-integration. This seems inconsistent.

Understanding the background of this design decision would be very helpful for understanding Spring Batch.

Thank you!

## コメント

### コメント 1 by fmbenhassine (2026-01-13)

Great question! 

Have you noticed that asynchronous processing APIs (ie `AsyncItemProcessor` and `AsyncItemWriter`) are also in the integration module even though they are not related to Spring Integration?

There is a difference between a feature that is built in the framework (`ChunkOrientedStep`'s `processChunkConcurrently`) and an API that users can use to customise the framework's behaviour.

When I introduced local chunking, I wanted all async processing APIs to be colocated in the same module (even though the built in concurrency feature (ie `ChunkOrientedStep`'s `processChunkConcurrently` is in the `core` module). Even though the name of the module `spring-batch-integration` might refer to Spring Integration, I believe it is more about general integration patterns rather than exclusive support for Spring Integration. Do you see the nuance? I know it's subtle.

When I worked on v6, I thought about this and had two options:

1. Either move `AsyncItemProcessor` and `AsyncItemWriter` to the `core` module and introduce local chunking in the `core` module as well
2. Or keep `AsyncItemProcessor` and `AsyncItemWriter` in the `integration` module and introduce local chunking in the `integration` module as well (next to other asynchronous processing APIs)

While I went with option 2, I probably should have gone with option 1.

> Understanding the background of this design decision would be very helpful for understanding Spring Batch.

Does this clarify things a bit better?

### コメント 2 by fmbenhassine (2026-05-06)

I am reopening this to consider option 1.

Users might want to use local chunking and async processor/writer without having to depend on `spring-batch-integration` (and all its transitive dependencies). The change would be to move interfaces/classes between two modules (no impact on features, only import statements change, unless these features use APIs from the integration module).

### コメント 3 by won-seoop (2026-05-30)

I'd like to work on this issue if that's okay.

Based on the discussion, I can first investigate which classes would need to be moved from spring-batch-integration to spring-batch-core, and then prepare a focused PR that relocates the APIs without changing their behavior.

I can also update the affected tests, samples, and documentation as needed.

### コメント 4 by fmbenhassine (2026-05-30)

@won-seoop you are welcome to contribute to the project! Thank you for your offer to help.

### コメント 5 by won-seoop (2026-06-01)

Opened PR #5409 for this issue: https://github.com/spring-projects/spring-batch/pull/5409

### コメント 6 by dtrbi (2026-06-03)

Any chance to squeeze this issue in  6.0.4?  🥺
