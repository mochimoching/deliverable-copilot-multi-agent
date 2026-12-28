# Remote-chunking implementation does not support parallel executions of the same job

**Issue番号**: #1372
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2012-10-18
**ラベル**: type: bug, in: integration, has: votes, has: minimal-example
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/1372

## 内容

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** opened **[BATCH-2228](https://jira.spring.io/browse/BATCH-2228?redirect=false)** and commented

Current implementation of the remote-chunking does not support same job instance executing in parallel (2 different job executions). For example running same job with different parameters at the same time. These two job executions are stealing each others reply messages.


---

**Affects:** 3.0.0

**Issue Links:**
- [BATCH-2507](https://jira.spring.io/browse/BATCH-2507) ChunkMessageChannelItemWriter Reply Channel Issues
 (_**"is duplicated by"**_)
- [BATCH-2508](https://jira.spring.io/browse/BATCH-2508) ChunkMessageChannelItemWriter Reply Channel Issues
 (_**"is duplicated by"**_)


## コメント

### コメント 1 by spring-projects-issues (2012-10-18)

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** commented

Forgot to add that Spring Batch supports it and therefore I believe that the remote-chunking implementation is breaking the contract


### コメント 2 by spring-projects-issues (2012-11-01)

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** commented

At the time of raising this bug I was not clear on the terminology. So the correct wording is:"Remote-chunking implementation does not support executing different job instances in parallel"


### コメント 3 by spring-projects-issues (2014-05-12)

**[Michael Minella](https://jira.spring.io/secure/ViewProfile.jspa?name=mminella)** commented

Without seeing your configuration, I'd assume this is due to the way the transport layer is configured.  There is nothing within Spring Batch that will filter out messages for one job execution or another.  That would be up to the developer to configure in the Spring Integration related components.


### コメント 4 by akashsharma3030 (2023-01-09)

Is there any solution for this problem of running parallel execution of spring remote chunking job

### コメント 5 by fmbenhassine (2023-01-12)

@akashsharma3030 

> Is there any solution for this problem of running parallel execution of spring remote chunking job

Similar to the `MessageChannelPartitionHandler` that should be step-scoped or job-scoped to support parallel executions (see [the note in its Javadoc](https://docs.spring.io/spring-batch/docs/current/api/org/springframework/batch/integration/partition/MessageChannelPartitionHandler.html)),  Have you tried to make the `ChunkMessageChannelItemWriter` step-scoped?

I think the lack of a minimal example is what is missing to address this issue and fix it correctly. So if you have a reproducer, it would be of a great help to share it with us. 




### コメント 6 by Vanguard-Fx (2023-01-27)

@fmbenhassine i think this issue is related to this thread:
https://stackoverflow.com/a/37334833/16742414

I'm running in the same issue. My business logic needs to run more than one job in parallel, but using the same channel they collide

I've created an example project with this problem here: https://github.com/Vanguard-Fx/SpringBatchRemoteChunking


### コメント 7 by fmbenhassine (2026-06-03)

I wonder if this is similar to #4133, where we need to use a `SubscribableChannel` instead of a `PollableChannel` in `ChunkMessageChannelItemWriter`.

Planning this for 6.1 to include the same fix in both classes at the same time.
