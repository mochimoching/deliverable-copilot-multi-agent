# Step ExecutionContext gets updated on transaction rollback

**Issue番号**: #1145
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2015-12-04
**ラベル**: type: bug, in: core, has: minimal-example, related-to: transaction-management, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/1145

## 内容

**[Daniel Stuckert](https://jira.spring.io/secure/ViewProfile.jspa?name=danielstuckert)** opened **[BATCH-2457](https://jira.spring.io/browse/BATCH-2457?redirect=false)** and commented

When an exception is thrown in a chunked step and the execution context has been updated while processing items the execution context gets updated. This causes a problem when information about the processed items has been stored in the context. The business transaction has been rolled back and the items have not been committed to the database, but the execution context does not reflect the rollback.

The expectation is that the execution context gets rolled back.

To reproduce the problem run the attached test

The read and write-count have a similar problem. They get updated as well when the transaction is rolled back.


---

**Affects:** 3.0.5

**Attachments:**
- [batch-execution-context-test.zip](https://jira.spring.io/secure/attachment/23231/batch-execution-context-test.zip) (_14.13 kB_)

