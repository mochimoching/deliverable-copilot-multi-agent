# Enhance documentation about leveraging `IteratorItemReader` to reuse scrolling APIs from Spring Data

**Issue番号**: #4484
**状態**: closed | **作成者**: scordio | **作成日**: 2023-11-10
**ラベル**: in: documentation, type: enhancement, related-to: item-readers-writers, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4484

## 内容

Spring Data Commons 3.1 introduced the concept of [scrolling](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html) (spring-projects/spring-data-commons#2787) and I'm particularly interested in scrolling using [keyset-filtering](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html#repositories.scrolling.keyset), which provides [performance benefits](https://use-the-index-luke.com/no-offset) with large datasets.

It would be nice to have an item reader compatible with this concept.

As far as I can judge, `RepositoryItemReader` is highly coupled with `PagingAndSortingRepository`, therefore an extension doesn't seem to be the right direction as scrolling is supposed to work with any `Repository`.

Therefore, my proposal would be to introduce a new `ItemReader`, maybe a `ScrollingRepositoryItemReader`?

Happy to work on a PR in case the idea is accepted.

My concrete use case: in several Batch & JPA-based projects that are still on Spring Boot 2.7, scrolling based on keyset-filtering is currently achieved via a custom `AbstractPaginatedItemReader` with an underlying Spring Data JPA repository using QueryDSL predicates. After upgrading to Spring Boot 3, the QueryDSL predicates will be replaced by the Spring Data scrolling API. I would also be very happy to throw away the custom item reader if Spring Batch offered an idiomatic way to achieve the same result.

## コメント

### コメント 1 by scordio (2024-12-03)

I'm reconsidering my previous suggestion to add a new `ScrollingRepositoryItemReader`.

Maybe there is a way to generalize `RepositoryItemReader` and make it work with the new scrolling patterns, without breaking existing code. I have a few new setters in mind, paired with an overall check in `afterPropertiesSet` to verify that the reader is configured for either the current behavior or the scrolling one.

I'll look into it and try to come up with a proposal.

### コメント 2 by fmbenhassine (2025-10-07)

Thank you for opening this feature request!

> As far as I can judge, RepositoryItemReader is highly coupled with PagingAndSortingRepository, therefore an extension doesn't seem to be the right direction as scrolling is supposed to work with any Repository.

That's correct.

> Maybe there is a way to generalize RepositoryItemReader and make it work with the new scrolling patterns

Since scrolling is different than pagination, I would create a dedicated reader (following the unix philosophy of making one thing do one thing and do it well 😉). However, since the `Window` concept that scrolling is based on provides a `WindowIterator`, what about leveraging the existing `IteratorItemReader` from Spring Batch? Based on the example from Spring Data [docs](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html#repositories.scrolling.keyset), we would have something like this:

```java
interface UserRepository extends Repository<User, Long> {

  Window<User> findFirst10ByLastnameOrderByFirstname(String lastname, KeysetScrollPosition position);
}

WindowIterator<User> users = WindowIterator.of(position -> repository.findFirst10ByLastnameOrderByFirstname("Doe", position)).startingAt(ScrollPosition.keyset());

// Leverage Spring Batch's IteratorItemReader
IteratorItemReader<User> userItemReader = new IteratorItemReader<>(users);
```

This works with both offsets and keyset-filtering (which you are interested in). What do you think?

### コメント 3 by scordio (2026-08-02)

Sorry for the extremely slow feedback, @fmbenhassine 😅 

Absolutely, `IteratorItemReader` with the example you provided seems to do the job nicely, so no new reader would be necessary.

Do you think it would make sense to show this pattern somewhere in the reference documentation, perhaps in the [FAQ](https://docs.spring.io/spring-batch/reference/faq.html)? If not, I'm also happy to just close this issue.

### コメント 4 by fmbenhassine (2026-08-17)

No problem! Yes, I think documenting that pattern of API reuse would be great.

We have a section about [reusing services](https://docs.spring.io/spring-batch/reference/readers-and-writers/reusing-existing-services.html) through `ItemReaderAdapter`, so I think we can add a section about reusing APIs (like `Window` and `WindowIterator` from Spring Data, or any API that provides an iterator) through `IteratorItemReader`. The main page could be renamed from `Reusing Existing Services` to `Reusing Existing Services and APIs` with two sub-sections, one for services and one for APIs.

I will turn this issue into a documentation enhancement. You are welcome to contribute a PR, otherwise I will take care of the change.

### コメント 5 by scordio (2026-08-29)

Thanks for taking care of it, @fmbenhassine!
