# BatchObservabilityBeanPostProcessor doesn't respect manually configured `observationRegistry`

**Issue番号**: #5566
**状態**: closed | **作成者**: ahrytsiuk | **作成日**: 2026-09-29
**ラベル**: type: bug, in: core, related-to: observability
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5566

## 内容

**Bug description**
When defining Spring Batch configuration it's possible to define custom `ObservationRegistry` for a specific `Job` and/or `Step`:
```java
@Bean
public Job simpleLogJob1(JobRepository jobRepository, Step step1) {
    return new JobBuilder("simpleLogJob1", jobRepository)
            .incrementer(new RunIdIncrementer())
            .observationRegistry(new JobObservationRegistry())   // <---- customization
            .start(step1)
            .build();
}

@Bean
public Step step1(JobRepository jobRepository) {
    return new StepBuilder("step1", jobRepository)
            .tasklet(new EchoTasklet())
            .observationRegistry(new StepObservationRegistry())  // <---- customization
            .build();
}
```

However this customization is being overridden by the `BatchObservabilityBeanPostProcessor` when Spring Context contains bean of type `ObservationRegistry`:
- job override: https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L66-L68
- step override: https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L69-L71


**Environment**
- Spring Batch version: 5.0+

**Steps to reproduce**

1. Configure a bean of type `ObservationRegistry`
2. Configure custom `ObservationRegistry` (different from step 1) for a batch `Job`
3. Run application and check what is configured for a `Job` (defined in the step 2)

**Expected behavior**

- Custom defined `ObservationRegistry` for a `Job` and/or `Step` should be used and not overridden by the `BatchObservabilityBeanPostProcessor`.

**Minimal Complete Reproducible example**
- [gist](https://gist.github.com/ahrytsiuk/d7951ba37a50b3ebd4cb3ada34bf18f2)
- [minimal complete verifiable example](https://github.com/ahrytsiuk/spring-batch-issue) that reproduces the issue.




## コメント

### コメント 1 by fmbenhassine (2026-10-05)

This is a valid issue, thank you for raising it and for providing an example.
