# `JobRepository#findJobInstances(String)` treats `_` and `%` in the job name as wildcards

**Issue番号**: #5651
**状態**: closed | **作成者**: lim950808 | **作成日**: 2026-11-05
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5651

## 内容

**Bug description**
`JobRepository#findJobInstances(String)` (added in 6.0) uses `WHERE JOB_NAME LIKE :jobName` in `JdbcJobInstanceDao`, so `_` and `%` in the job name are treated as wildcards. For example, `findJobInstances("import_job")` also returns the instances of `import-job`.

The other lookups by job name in `JdbcJobInstanceDao` use `=`, and `MongoJobInstanceDao` matches the name exactly.

**Environment**
Spring Batch 6.0.x and main, JDBC job repository.

**Steps to reproduce**
```java
jobRepository.createJobInstance("import_job", new JobParameters());
jobRepository.createJobInstance("import-job", new JobParameters());

jobRepository.findJobInstances("import_job"); // returns 2 instances
```

**Expected behavior**
Only the instances of `import_job` are returned.

