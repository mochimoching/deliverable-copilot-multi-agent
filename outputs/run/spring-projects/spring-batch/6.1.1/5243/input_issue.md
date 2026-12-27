# Clarify the contract of JobExecutionListener#afterJob (status already saved, listeners should not alter the job outcome)

**Issue番号**: #5243
**状態**: closed | **作成者**: Ksul | **作成日**: 2026-01-28
**ラベル**: in: documentation, type: enhancement, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5243

## 内容

We use Spring Batch with an external scheduler (Control-M) and start our jobs via a REST API, which internally launches the job using the JobLauncher. Through this API, the JobRepository is periodically queried via the JobExplorer during execution in order to determine the job status. Since Spring Batch 6, this no longer works in the same way as in previous versions.

The reason for this behavior is the following commit:
https://github.com/spring-projects/spring-batch/commit/36068b5db84ff242032e9b00515454a84e0745d2

With this change, the job status is now written to the JobRepository **before** the afterJob method of the JobExecutionListener is invoked. This means that the scheduler may recognize the job as finished even though the code in the afterJob method is still being executed. This behavior is particularly hard to understand, since the job status can still be modified within the afterJob method.

As an example, we use the JobExecutionListener to perform reporting for the job. These reports must then be transferred to an archive system, which the scheduler is supposed to trigger as the next step after the job has finished. However, this reporting step can fail, in which case the overall job must be set to FAILED so that the scheduler does not trigger the next step.

Is this changed behavior intended, or is it a bug? With this implementation there is now no longer any way from outside to query via the JobRepository when the job has truly finished (i.e. including the execution of the afterJob method).

## コメント

### コメント 1 by fmbenhassine (2026-03-17)

> since the job status can still be modified within the afterJob method.

Can you please give me a link where you read this? It is not expected to change the job status in that method (even the javadoc mentions that the status should be queried there to act accordingly). If the status of the job was expected to be changed there, then the method would have been designed to return an `ExitStatus` (like `StepExecutionListener#afterStep`), but that does not make sense since no one will consume that exit status at that point (the job is finished).

https://github.com/spring-projects/spring-batch/commit/36068b5db84ff242032e9b00515454a84e0745d2 was introduced to fix a similar issue for steps that might happen for jobs as well (please check #4362).

Since `JobExecutionListener#afterJob` is not expected to change the job status (we might need to clarify this in the javadoc), you can safely query the job repository to check the job status (ie the commit https://github.com/spring-projects/spring-batch/commit/36068b5db84ff242032e9b00515454a84e0745d2 does not have any side effect)

### コメント 2 by DiSc-2000 (2026-05-29)

Hello,
to clarify, what Ksul probably means: In _afterJob(JobExecution ex)_ you can set an other **ExitStatus** into the JobExecution-instance. This might be used for persisting a custom ExitStatus.

The second, separate aspect of the ticket is the reporting problem. When the scheduler is polling the job repository DB to see if the job has ended (according to the job status), it now may miss information that is written in afterJob (e.g. a final log file).
- One solution would be build an additional final step which write this data, but this would require to change all job configs which do this kind of reporting.
- An alternate solution might be to enhance the JobExecutionListener-interface with a new method _beforeShutdown(JobExecution ex)_ that is called by the batch framework before the job status is persisted into the repository.

Bye

### コメント 3 by fmbenhassine (2026-11-30)

> to clarify, what Ksul probably means: In _afterJob(JobExecution ex)_ you can set an other **ExitStatus** into the JobExecution-instance. This might be used for persisting a custom ExitStatus.

This is still possible, as there is a second job repository update after "afterJob".

In v5, `afterJob` was called (only) right after the job ended, when the execution handed to the listener already had its final status and end time in memory. The job repository, however, still showed the job as `STARTED`, with no end time, until the listener returned (`AbstractJob` saved the execution only once, after the callback). Therefore, one could be in an "afterJob" with a status "STARTED", and the same execution had two different states, depending on whether you read it from the listener or from the repository. This is the same problem as #4362 for steps.

> This means that the scheduler may recognize the job as finished even though the code in the afterJob method is still being executed. This behavior is particularly hard to understand, since the job status can still be modified within the afterJob method.

"afterJob" is not part of the job. It is an extension point that is called after the job has finished, after both successful and failed executions as mentioned in the javadocs of the method. No logic should be implemented in that method that could alter the outcome (ie the status) of the job ("FAILED", or "COMPLETED"), but one can change the _exit status_ to a custom one like "COMPLETED WITH SKIPS" for example. This is the same reasoning for step listeners (see my comment here https://github.com/spring-projects/spring-batch/issues/5074#issuecomment-4116284618): a listener should not have side effects on the job/step's execution status.

Therefore, the reporting step described in "However, this reporting step can fail, in which case the overall job must be set to FAILED so that the scheduler does not trigger the next step" should be implemented as a step, not in "afterJob". With that in place, the poller should not see a transient state.

I will clarify this in the Javadoc of `afterJob`: the status is already saved when the callback is called, and the listener is not meant to change it (except for a custom exit status). Any processing on which the final status depends belongs in a step. PR #5612 is related.


### コメント 4 by fmbenhassine (2026-12-03)

Resolved with #5612 and 9f481a16f432982282f9bf746ad8a8eb00d72e5a.
