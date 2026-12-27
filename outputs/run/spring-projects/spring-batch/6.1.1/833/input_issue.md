# Document how to handle asynchronous processing errors

**Issue番号**: #833
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2018-11-13
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/833

## 内容

**[Mahmoud Ben Hassine](https://jira.spring.io/secure/ViewProfile.jspa?name=mbenhassine)** opened **[BATCH-2773](https://jira.spring.io/browse/BATCH-2773?redirect=false)** and commented

As discussed in [PR 366](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-437273137), the reference documentation should be updated to explain how to listen to processing errors when using the `AsyncItemProcessor`. Note that the javadoc says that the `ItemProcessListener.onProcessError(Object, Exception) will not be called` but it would be great if the docs show how to address this requirement as explained with the example [here](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-436929835).


---

**Affects:** 4.1.0

**Issue Links:**
- [BATCH-2371](https://jira.spring.io/browse/BATCH-2371) ItemProcessListener.onProcessError() not called when using AsycnItemProcessor


1 votes, 1 watchers

