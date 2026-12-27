# Indexing recommendations table in the schema appendix does not match the queries issued since 4.2

**Issue番号**: #5549
**状態**: closed | **作成者**: benelog | **作成日**: 2026-09-19
**ラベル**: in: documentation, type: bug
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5549

## 内容

The [Recommendations for Indexing Metadata Tables](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables) section lists the `WHERE` clauses that the DAO implementations use, so that users can decide which columns to index. The table has not changed since it was written and no longer matches the queries in `JdbcStepExecutionDao` and `JdbcJobExecutionDao`. I checked against 6.0.5 and `main`, where the queries below are identical.

## Rows that do not match the code

### `BATCH_STEP_EXECUTION`, `STEP_NAME = ? and JOB_EXECUTION_ID = ?`, "Before each step execution"

No query in `JdbcStepExecutionDao` uses this clause. Since 4.2.0 (commit 62a8f441, BATCH-2716), `SimpleStepHandler` finds the last step execution through `JobRepository#getLastStepExecution(JobInstance, String)`, and the DAO runs a join. `countStepExecutions` (4.3.0, commit b50c665f) uses the same join:

```sql
SELECT ...
FROM BATCH_JOB_EXECUTION JE
    JOIN BATCH_STEP_EXECUTION SE ON SE.JOB_EXECUTION_ID = JE.JOB_EXECUTION_ID
WHERE JE.JOB_INSTANCE_ID = ? AND SE.STEP_NAME = ?
```

So the columns hit before each step execution are `BATCH_JOB_EXECUTION.JOB_INSTANCE_ID`, `BATCH_STEP_EXECUTION.JOB_EXECUTION_ID` (the join column) and `BATCH_STEP_EXECUTION.STEP_NAME`.

### `BATCH_STEP_EXECUTION`, `VERSION = ?`, "On commit interval"

The actual clause is `STEP_EXECUTION_ID = ? AND VERSION = ?` (`UPDATE_STEP_EXECUTION` and `DELETE_STEP_EXECUTION`). The primary key already narrows it to one row, so an index on `VERSION` does not help. The table's title says primary keys are excluded, and this row should be excluded for the same reason.

### `BATCH_JOB_EXECUTION_PARAMS`, `JOB_EXECUTION_ID = ?` is missing

`JdbcJobExecutionDao#getJobExecution(long)` loads the parameters with `FIND_PARAMS_FROM_ID` every time a job execution is loaded. On a launch for an existing job instance, `TaskExecutorJobLauncher` loads every execution of the instance, so the query runs once per execution. The table has no primary key, and this is the column #5360 was about: since 6.0.4 the Oracle script creates `BATCH_JOB_EXEC_PARAMS_IDX` for it, the other scripts do not, and the appendix does not mention it.

### `BATCH_JOB_EXECUTION`, `JOB_INSTANCE_ID = ?`, "Every time a job is restarted"

Still accurate for `GET_LAST_JOB_EXECUTION_ID` and `GET_JOB_EXECUTION_IDS_BY_INSTANCE_ID`, but `TaskExecutorJobLauncher` runs both on every launch for an existing job instance, not only on a restart. Minor compared with the rows above.

## Related

#4551 asks to add foreign key columns to this section (PRs #5419 and #5425). This issue is about the existing rows not matching the code, so I kept it separate. I will submit a PR that updates the table.


## コメント

### コメント 1 by benelog (2026-09-19)

PR: https://github.com/spring-projects/spring-batch/pull/5550
