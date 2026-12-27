# Aggregator of remote partitions is not passed all worker steps upon controller restart

**Issue番号**: #5158
**状態**: closed | **作成者**: brian-mcnamara | **作成日**: 2025-12-10
**ラベル**: type: bug, in: integration, has: minimal-example
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5158

## 内容

Bug description
In a remote partitioned job, with a controller and workers, if the controller job is stopped (for example when the pod is killed and the job is gracefully shutdown), if the remote workers steps complete, and the controller job is restarted, if the job progression is to pass the result to a aggregator, the aggregator is passed an empty list of step executions, even tho the remote steps completed successfully. 

This is due to SimpleStepExecutionSplitter filtering out the executions since they were completed.

Environment
Spring boot 4.0.0, batch 6.0.0, batch-integration 6.0.0, JDK21
However this is also a issue in batch 5

Steps to reproduce

See https://github.com/brian-mcnamara/SpringBatch6/tree/shutdownAggregator for example repo

(can be run with ./gradlew run) Specifically note [line 235](https://github.com/brian-mcnamara/SpringBatch6/blob/shutdownAggregator/src/main/java/com/example/batchpartitionbug/BatchPartitionBugApplication.java#L235) which expects the aggregator to be passed a list of two step executions.

Expected behavior

When the aggregator is called, it should contain the steps the worker completed.

## コメント

### コメント 1 by banseok1216 (2026-01-24)

> **Bug description**
> In a remote partitioned job, with a controller and workers, if the controller job is stopped (for example when the pod is killed and the job is gracefully shutdown), if the remote workers steps complete, and the controller job is restarted, if the job progression is to pass the result to a aggregator, the aggregator is passed an empty list of step executions, even tho the remote steps completed successfully.
>
> This is due to SimpleStepExecutionSplitter filtering out the executions since they were completed.
>
> **Expected behavior**
> When the aggregator is called, it should contain the steps the worker completed.

Based on the current restart intent, this appears to be the intended behavior.

Since the splitter only returns "partitions that need to be re-executed in this attempt," if all workers complete their partitions while the controller is down, Spring Batch will assume there are no more to re-execute, resulting in an empty list of executions passed to the handler/aggregator.

If you want a final aggregation across the entire JobInstance (including partitions that have already completed), that's a different aggregation intent than the current behavior.
 Possible options include:
• Changing the aggregation method so that the aggregation input is not the "list of partitions re-executed in this attempt," but rather the partitioned StepExecutions stored in the JobInstance (including those already COMPLETED).
• Adding an opt-in aggregation mode for partitioning (e.g., existing behavior vs. including already completed partitions).

### コメント 2 by brian-mcnamara (2026-01-24)

Thanks @banseok1216 for taking a look. If this is the expected behavior and not a bug I'll close this out. Thanks for providing options! 

### コメント 3 by fmbenhassine (2026-02-04)

Thank you for reporting this, @brian-mcnamara ! And thank you @banseok1216 for the follow up.

To me, this is a bug, because the controller job is marked as failed even if all partitions have completed successfully. No matter what the aggregator receives on restart, restarting the failed job should mark it as completed if all partitions have completed successfully in the meantime.

I am reopening this issue for deeper investigation and fix.

### コメント 4 by fmbenhassine (2026-02-04)

Somehow related to #4831

### コメント 5 by answndud (2026-03-05)

Hi team, I'd like to work on this issue.\n\nI will start by reproducing the restart scenario from the minimal example and then propose a focused fix so that a restarted manager job can complete when partitions were already completed while the manager was down.\n\nI will share a PR once I have a reproducible failing test and patch.

### コメント 6 by answndud (2026-03-05)

I opened PR #5318 with a proposed fix and tests for this restart aggregation behavior.\n\nSummary:\n- include completed partition executions on restart for aggregation\n- avoid re-executing already completed partitions\n- add splitter/handler/partition-step coverage

### コメント 7 by XhstormR (2026-09-23)

ping

### コメント 8 by fmbenhassine (2026-09-30)

Fixed in 57558bd35. A quick note on the approach, since there was some discussion above about whether this is intended behaviour: @banseok1216 was right that `SimpleStepExecutionSplitter` is doing what it is documented to do. `split()` is specified to return only the executions that need to be restarted, and I did not want to change that. A splitter returning already completed executions would make any `PartitionHandler` that calls `split()` directly re-dispatch finished work to workers.

The actual bug is one level up, in `PartitionStep`: it uses the `PartitionHandler` result both as "the partitions I just ran" and as "the partitions to aggregate". Those are two legitimately different sets, and on a restart the second one silently collapses into the first. So the fix aggregates over the union of the handler result and the partitions that already completed in previous runs of the same job instance, keyed by partition name so nothing gets counted twice. `RemoteStepExecutionAggregator` needed a small change too, as it was dropping anything not belonging to the current `JobExecution`.

While investigating I also found a related problem that is not limited to the case reported here: the aggregated metrics of the manager step are wrong after any partitioned restart, not just when all partitions completed. With one partition completed and one failed, each writing 3 items:

```
run 1: managerStep -> FAILED    writeCount=6   (correct)
run 2: managerStep -> COMPLETED writeCount=3   (should be 6)
```

The restarted manager step persisted a write count of 3 for work that actually wrote 6 rows, because only the re-executed partition was aggregated. The same fix covers this as well.

Thanks @brian-mcnamara for the reproducer, and @answndud for the PR (I explained in #5318 why I went a different way).
