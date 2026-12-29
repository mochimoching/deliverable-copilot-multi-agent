# Support specifying resource locations using a pattern in MultiResourceItemReaderBuilder

**Issue番号**: #5056
**状態**: closed | **作成者**: benelog | **作成日**: 2025-10-28
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5056

## 内容

`MultiResourceItemReaderBuilder` currently allows setting resources via the `resources(Resource[])` method:

```java
return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .resources(new Resource[] { r1, r2, r3, r4 })
    .name("multiFileReader")
    .build();
```

In many cases, multiple files need to be specified using a pattern.
While this can be achieved manually using the PathMatchingResourcePatternResolver class:

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
Resource[] resources = resourcePatternResolver.getResources("file:/home/logs/*.csv");

return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .resources(resources)
    .name("multiFileReader")
    .build();
```

It would be more convenient if MultiResourceItemReaderBuilder itself could directly accept a resource pattern.
In older XML-based configurations in Spring Framework , resource arrays defined with patterns were automatically resolved by `PathMatchingResourcePatternResolver.`
Given that background, it feels natural to provide a similar capability in the builder API.

I’d like to propose adding a method like MultiResourceItemReaderBuilder.resourcesPattern(String) to support this use case:

```java
return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .filesPattern("/home/logs/*.csv")
    .name("multiFileReader")
    .build();
```

Since this would be a relatively simple enhancement, I’d be happy to submit a Pull Request myself if the team agrees with the need for it.

## コメント

### コメント 1 by fmbenhassine (2026-09-16)

Thank you for opening this feature request. I agree on the improvement, but I would rather overload the `resources` method than introducing a new one, something like:

```java
@Bean
public MultiResourceItemReader<User> multiResourceReader() {
	return new MultiResourceItemReaderBuilder<User>()
					.delegate(fileReader())
					.resources("file:/home/logs/*.csv")
					.build();
}
```

### コメント 2 by fmbenhassine (2026-09-16)

Resolved with #5071, refined in 8ce6762a1c6dea6e30c5a78357ebc74112c29d31.
