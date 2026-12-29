# Replace CopyOnWriteArrayList with ArrayList in JdbcPagingItemReader and JpaPagingItemReader for performance and correctness

**Issue番号**: #5112
**状態**: closed | **作成者**: banseok1216 | **作成日**: 2025-11-27
**ラベル**: in: infrastructure, type: enhancement, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5112

## 内容

**Bug description**

JdbcPagingItemReader and JpaPagingItemReader create the internal results list as a CopyOnWriteArrayList:

```java
if (results == null) {
    results = new CopyOnWriteArrayList<>();
} else {
    results.clear();
}
```

However, paging readers are strictly single-threaded.
AbstractPagingItemReader#doRead() already serializes access with an internal lock:

```java
this.lock.lock();
try {
    ...
} finally {
    this.lock.unlock();
}
```

Because there is no concurrent access to results, using CopyOnWriteArrayList provides no benefit and introduces unnecessary write-cost overhead. A regular ArrayList is sufficient and more appropriate for this use case.

This is not a functional bug, but the current choice of collection does not match the actual access pattern of the readers.

**Environment**


- Spring Batch version: 6.0.0
- Java version: Java 21

**Expected behavior**
Since paging readers operate in a single-threaded, sequential manner, the internal list should use ArrayList instead of CopyOnWriteArrayList.

## コメント

### コメント 1 by quaff (2025-12-05)

Yes, it's an improvement, but it's not so bad since only `CopyOnWriteArrayList::addAll` called.
