# JobFlowExecutor leaks a StepExecution across job executions on a shared thread when no transition matches a step's ExitStatus

**Issue番号**: #5514
**状態**: closed | **作成者**: MenschNestor | **作成日**: 2026-09-01
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5514

## 内容

*Disclosure up front so you can stop reading here if AI-assisted reports are unwelcome: this analysis was assisted by an AI tool. Every claim below was checked against the cited Spring Batch sources, and the attached example was built and run to confirm the behaviour it describes.*

**Bug description**

`JobFlowExecutor` keeps the current step execution in a **static** field:

```java
// JobFlowExecutor.java:45
private static final ThreadLocal<StepExecution> stepExecutionHolder = new ThreadLocal<>();
```

The holder is cleared only by `close()`. In `SimpleFlow.resume`, `executor.close()` is called in both `catch` blocks and after the loop, but `nextState(...)` sits *outside* the guarded `try`:

```java
// SimpleFlow.java, resume(...)
try {
    status = state.handle(executor);
    stepExecution = executor.getStepExecution();
}
catch (FlowExecutionException e) { executor.close(new FlowExecution(stateName, status)); throw e; }
catch (Exception e)              { executor.close(new FlowExecution(stateName, status)); throw new FlowExecutionException(...); }

state = nextState(stateName, status, stepExecution);   // throws here, no close()
```

`FlowJob.doExecute` catches and rethrows without a `finally`, so nothing clears the holder either.

So when a step ends with an `ExitStatus` the flow does not cover, `nextState` throws `FlowExecutionException: Next state not found ...` and that job's `StepExecution` stays bound to the thread after the job execution has ended. Because the holder is static, every later `JobFlowExecutor` on that thread sees it.

The next job execution on that thread calls `abandonStepExecution()` from `StepState.handle`, *before* running its own step:

```java
// JobFlowExecutor.java:100
public void abandonStepExecution() {
    StepExecution lastStepExecution = stepExecutionHolder.get();
    if (lastStepExecution != null && lastStepExecution.getStatus().isGreaterThan(BatchStatus.STOPPING)) {
        lastStepExecution.upgradeStatus(BatchStatus.ABANDONED);
        jobRepository.update(lastStepExecution);
    }
}
```

That reads and writes a `StepExecution` the current job execution does not own. Three consequences, all reproduced by the attached example:

1. **The job disables itself.** Its own next execution abandons the step execution left behind by the previous one. `SimpleStepHandler.shouldStart` returns `false` for `ABANDONED`, so the step is never executed again — every later launch logs "Step already complete or not restartable, so no action to execute", the flow receives `FAILED`, and the run fails. One job, one thread, no concurrency required.
2. **An unrelated job is corrupted.** When a different job runs next on that thread, it abandons the *first* job's step execution and permanently disables it. This happens even when the second job's own flow is perfectly well formed — it is punished for a defect in a job it has nothing to do with.
3. **`OptimisticLockingFailureException` in jobs that never owned the row.** `isGreaterThan(STOPPING)` is also satisfied by `ABANDONED`, so the row keeps being re-updated. Across a thread pool, each thread retains its own copy; once one thread's update bumps the version, the copies held by other threads are stale:

```
org.springframework.dao.OptimisticLockingFailureException: Attempt to update step execution id=442
  with wrong version (340), where current version is 341
    at org.springframework.batch.core.repository.dao.jdbc.JdbcStepExecutionDao.updateStepExecution(JdbcStepExecutionDao.java:252)
    at org.springframework.batch.core.repository.support.SimpleJobRepository.update(SimpleJobRepository.java:174)
    ...
    at org.springframework.batch.core.job.flow.JobFlowExecutor.abandonStepExecution(JobFlowExecutor.java:104)
    at org.springframework.batch.core.job.flow.support.state.StepState.handle(StepState.java:67)
    at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:166)
Wrapped by: org.springframework.batch.core.job.flow.FlowExecutionException: Ended flow=ocrJob at state=ocrJob.step0 with exception
```

Note the step execution id in that trace belongs to a step of a *different* job than the one whose flow is reported as failing.

We hit this in production. One job with an incomplete flow definition stopped processing entirely until the service was restarted, and took scheduled runs of three unrelated jobs down with it. Our flow definition was incomplete, and we accept that this makes *that* job fail — the documented behaviour for an uncovered `ExitStatus`. What we did not expect is that it silently corrupts the batch metadata of other jobs.

**Environment**

* Spring Batch 6.0.3 in the production incident; the attached example runs against 6.0.4. The relevant code in `JobFlowExecutor` and `SimpleFlow` is unchanged between them and on `main` as of 2026-09-01, so the cited line numbers apply to all three.
* Spring Boot 4.0.6
* Java 21
* H2, in-memory, JDBC `JobRepository`
* Jobs launched from Spring `@Scheduled` cron tasks on a `ThreadPoolTaskScheduler` with 9 threads, using the auto-configured `JobOperator` with its default `SyncTaskExecutor`, so job executions run directly on the shared scheduler threads

The shared-thread condition is what makes this visible. Any setup that launches jobs from a pooled executor can hit it.

**Steps to reproduce**

The attached example does all of this; in short:

1. Configure a job whose flow covers only one exit status, for example `new JobBuilder("jobA", jobRepository).start(step).on("COMPLETED").stop().end().build()`. This shape is what keeps a `JobInstance` relaunchable on a schedule.
2. Make the step fail, so its `ExitStatus` is `FAILED`.
3. Run the job. It fails with `FlowExecutionException: Next state not found in flow=jobA for state=jobA.step0 with exit status=FAILED`.
4. Run it again **on the same thread**. Its step execution is marked `ABANDONED` and the step is not executed. It never will be again.
5. Substituting any other job in step 4 corrupts `jobA`'s step execution in the same way, whatever that other job's flow looks like.
6. Repeating across a small thread pool additionally produces the `OptimisticLockingFailureException` above.

Our real jobs also set `allowStartIfComplete(true)` on the step, since a relaunchable job needs it to re-run a step that completed. It plays no part here — the failing path never reaches the `COMPLETED` branch of `shouldStart` — and the attached example reproduces identically with and without it. Omitted there to keep the example minimal.

**Expected behavior**

A job execution should never read or write another job execution's `StepExecution`. Specifically:

* `stepExecutionHolder` should not be `static`. It holds per-execution state, and `JobFlowExecutor` is already created per job execution in `FlowJob.doExecute`, so the modifier appears to be the only thing making this state JVM-wide.
* The holder should be cleared whenever a flow terminates, including when `nextState` throws — for example by moving `nextState` inside the guarded block, or by clearing in a `finally`.

Either change alone breaks the chain; both look independently worth doing.

An incomplete flow definition is a configuration error on our side and should fail the job that has it. It should not be able to mark another job's step execution `ABANDONED`, or make unrelated jobs fail with optimistic locking errors.

**Minimal Complete Reproducible example**

Attached: `spring-batch-mcve.zip` (built from your template; `pom.xml` plus one class, no `target` directory).

```shell
unzip spring-batch-mcve.zip && cd spring-batch-mcve
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration
```

Four scenarios, each on its own thread because the leak is thread-bound:

```
SCENARIO 1 - a job with an uncovered ExitStatus never runs its step again
  times the step actually ran : 1   (expected 2)
  step execution status       : ABANDONED

SCENARIO 2 - control: the same job, with a catch-all transition
  times the step actually ran : 2   (expected 2)
  step execution status       : FAILED

SCENARIO 3 - an unrelated job corrupts the first job's StepExecution
  leakingJob step status, before innocentJob runs : FAILED
  leakingJob step status, after  innocentJob runs : ABANDONED
  leakingJob step runs before / after relaunch    : 1 / 1

SCENARIO 4 - retained stale copies collide with OptimisticLockingFailureException
  worker-2 causes :
      JobExecutionException: Flow execution ended unexpectedly
      FlowExecutionException: Ended flow=jobC at state=jobC.step0 with exception
      OptimisticLockingFailureException: Attempt to update step execution id=1 with wrong version (4), where current version is 5

ALL SCENARIOS BEHAVED AS DESCRIBED
```

Scenario 2 is the control: the same job with `.from(step).on("*").fail()` added runs its step on both launches and leaves it `FAILED`, so the missing transition is the only difference between a job that recovers and one that never runs again. In scenario 3 `innocentJob` has a well-formed flow and a different `JobRepository` entry, and is still able to abandon `leakingJob`'s step execution because the two share a thread.

Searched the tracker before filing: `JobFlowExecutor`, `abandonStepExecution`, `stepExecutionHolder`, `FlowExecutor`, `ThreadLocal`, `Next state not found`, `ABANDONED`, and the `related-to: optimistic-locking` label. The closest existing report is #1826, but that is the commit-failure path in `AbstractStep.execute` and a different mechanism.

[spring-batch-mcve.zip](https://github.com/user-attachments/files/31704251/spring-batch-mcve.zip)

## コメント

### コメント 1 by MenschNestor (2026-09-01)

Updated example attached, replacing the one in the description. Same four scenarios and the same behaviour; two changes, both about making the output readable.

**Scenario 4 now prints the exception.** Spring Batch does log it, at ERROR from `AbstractJob`, but `exec:java` runs inside Maven's JVM and shares its SLF4J binding, so whether that reaches the console depends on how Maven was invoked. A colleague running the first version saw only a one-line summary and reasonably concluded the scenario had not reproduced. It now prints the stack trace itself:

```
org.springframework.dao.OptimisticLockingFailureException: Attempt to update step execution id=1 with wrong version (4), where current version is 5
	at org.springframework.batch.core.repository.dao.jdbc.JdbcStepExecutionDao.updateStepExecution(JdbcStepExecutionDao.java:256)
	at org.springframework.batch.core.repository.support.SimpleJobRepository.update(SimpleJobRepository.java:171)
	...
	at jdk.proxy3/jdk.proxy3.$Proxy27.update(Unknown Source)
	at org.springframework.batch.core.job.flow.JobFlowExecutor.abandonStepExecution(JobFlowExecutor.java:104)
	at org.springframework.batch.core.job.flow.support.state.StepState.handle(StepState.java:67)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:166)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.start(SimpleFlow.java:141)
	at org.springframework.batch.core.job.flow.FlowJob.doExecute(FlowJob.java:135)
```

That is the same shape as the production trace in the description: the update reaching `JdbcStepExecutionDao` comes from `abandonStepExecution`, called by `StepState.handle` before the current job execution runs any step of its own.

**The deliberate step failure no longer carries a stack trace.** Spring Batch stores it in the StepExecution's `exitDescription` and logs that back on every later launch, so the previous version buried its own findings under repeated 25-line traces of an exception that is not the point. The failure is now a stackless exception, which leaves the framework's own evidence readable on one line:

```
INFO o.s.b.core.job.SimpleStepHandler - Step already complete or not restartable, so no action to
execute: StepExecution: id=1, version=4, name=jobAStep, status=ABANDONED, exitStatus=FAILED, ...
```

Nothing else changed, and the observed behaviour is identical.

[spring-batch-mcve.zip](https://github.com/user-attachments/files/31704971/spring-batch-mcve.zip)

### コメント 2 by jjj-n (2026-09-08)

I'd like to work on this issue. I've reproduced the reported behavior and prepared a fix with regression tests covering executor cleanup and isolation between job executions. I'll open a PR shortly.


### コメント 3 by fmbenhassine (2026-10-05)

This is a valid issue, thank you for raising it. Seems like a regression in 74975c506.

I planned the fix for the next release.
