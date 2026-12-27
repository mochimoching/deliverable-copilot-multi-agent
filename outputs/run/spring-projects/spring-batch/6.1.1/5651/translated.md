*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:52:54に生成されました）*

# JobRepository#findJobInstances(String)がジョブ名の_と%をワイルドカードとして扱う

**Issue番号**: #5651
**状態**: closed | **作成者**: lim950808 | **作成日**: 2026-11-05
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5651

## 内容

**バグの説明**
`JobRepository#findJobInstances(String)`（6.0で追加）は、`JdbcJobInstanceDao`で`WHERE JOB_NAME LIKE :jobName`を使用しているため、ジョブ名に含まれる`_`と`%`がワイルドカードとして扱われます。たとえば、`findJobInstances("import_job")`は`import-job`のインスタンスも返します。

`JdbcJobInstanceDao`におけるジョブ名による他の検索では`=`を使用しており、`MongoJobInstanceDao`は名前を完全一致で照合します。

**環境**
Spring Batch 6.0.xおよびmain、JDBCジョブリポジトリ。

**再現手順**
```java
jobRepository.createJobInstance("import_job", new JobParameters());
jobRepository.createJobInstance("import-job", new JobParameters());

jobRepository.findJobInstances("import_job"); // returns 2 instances
```

**期待される動作**
`import_job`のインスタンスのみが返されます。
