# Document how the task executor bounds the concurrency of a multi-threaded step

**Issue番号**: #5657
**状態**: closed | **作成者**: gpehh | **作成日**: 2026-11-08
**ラベル**: in: documentation, type: enhancement, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5657

## 内容

How can we prevent the main/step execution thread from executing chunk processing tasks when all 10 ThreadPoolTaskExecutor worker threads are busy? can we make the submitting thread wait until one of the worker threads becomes available, ensuring that chunk processing is always executed by the configured worker threads?

executor.setCorePoolSize(10);
executor.setMaxPoolSize(10);
executor.setQueueCapacity(0);
executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy()); 

## コメント

### コメント 1 by fmbenhassine (2026-11-25)

Thanks for the question. This is the behaviour of the rejection policy configured on your executor rather than something the step decides.

`CallerRunsPolicy` runs a task that cannot be accepted in the thread that submitted it. With `queueCapacity` set to `0` and all workers busy, every extra task is rejected and executed by the thread running the step, so you can briefly have 11 items in flight instead of 10.

For each chunk, the step submits one task per item (at most `chunkSize` tasks), waits for all of them, then writes. Only the item processing runs on the executor. The step has no throttling of its own: `throttleLimit` was deprecated in favor of limiting concurrency on the task executor, so the number of concurrent threads is controlled by the executor's pool size, queue capacity and rejection policy.

To make sure items are always processed by the configured workers, you can:

1. **Use a queue that can hold the tasks of a chunk.** Nothing is rejected, so the policy never applies:

   ```java
   executor.setCorePoolSize(10);
   executor.setMaxPoolSize(10);
   executor.setQueueCapacity(chunkSize); // at least the chunk size
   ```

2. **Use a `SimpleAsyncTaskExecutor` with a concurrency limit.** The submitting thread blocks until a slot is free:

```java
SimpleAsyncTaskExecutor executor = new SimpleAsyncTaskExecutor("spring_batch");
executor.setConcurrencyLimit(10);
```
                                                                                                                                     
3. Keep your pool and make the submitting thread wait with a blocking `RejectedExecutionHandler` instead of `CallerRunsPolicy`. With queueCapacity 0, put hands the task to a worker as soon as one is idle:

```java
executor.setRejectedExecutionHandler((task, pool) -> {
    try {
        pool.getQueue().put(task);
    }
    catch (InterruptedException ex) {
        Thread.currentThread().interrupt();
        throw new RejectedExecutionException("Interrupted while waiting for a worker thread", ex);
    }
});
```

I verified these configurations and none of them processes an item in the step thread, and concurrency never exceeds the pool size.

The reference documentation does not mention any of this today, so I will clarify the *Multi-threaded Step* section to explain how the executor's pool sizes, queue capacity and rejection policy bound the concurrency of the step.

### コメント 2 by gpehh (2026-11-25)

Thank you

### コメント 3 by gpehh (2026-11-25)

Thank you very much for the detailed explanation and for clarifying the internal mechanics of the step and executor configurations. Updating the reference documentation with these examples will be very helpful.

Regarding the migration path from Spring Batch 5 to Spring Batch 6: For applications currently using SimpleAsyncTaskExecutor alongside .throttleLimit(N) in v5, which of the three v6 options do you recommend as the best practice in terms of runtime performance and resource efficiency (especially for high-volume jobs processing millions of records)?

In terms of thread-creation overhead and GC pressure, is ThreadPoolTaskExecutor with setQueueCapacity(chunkSize) significantly more advantageous than SimpleAsyncTaskExecutor with setConcurrencyLimit(N)?

Based on your experience with Spring Batch internals and production workloads, which of these approaches would you recommend preferring for high-throughput batch processing, and under what conditions might one be favored over the other

### コメント 4 by fmbenhassine (2026-11-25)

Short answer: it depends, but we have always recommended a pooled task executor for this.

The step submits one task per item, so with millions of records the cost of getting a worker thread is paid millions of times. The Javadoc of `SimpleAsyncTaskExecutor` is explicit about it: *"This implementation does not reuse threads! Consider a thread-pooling TaskExecutor implementation instead, in particular for executing a large number of short-lived tasks."* So with it you get one platform thread per item, and the concurrency limit only bounds how many run at the same time, not how many are created.

For high-volume jobs on a dedicated executor, I would start with the pooled setup. But again, it depends, and the best way to proceed is to measure the performance of each approach empirically.

### コメント 5 by gpehh (2026-11-25)

Thank you very much for the detailed answers and insights. We actively rely on Spring Batch across our core infrastructure, so your guidance is greatly appreciated. Also, nice to meet you! :) @fmbenhassine 

### コメント 6 by fmbenhassine (2026-11-25)

Nice to meet you too, @gpehh ! Glad to help and glad to hear you actively rely on Spring Batch across your core infrastructure!
