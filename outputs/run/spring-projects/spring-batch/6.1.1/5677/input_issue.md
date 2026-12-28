# LateBindingAutowireCandidateResolver fails to resolve beans from child job application contexts

**Issue番号**: #5677
**状態**: closed | **作成者**: Ksul | **作成日**: 2026-11-20
**ラベル**: type: bug, in: core
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5677

## 内容

**Bug description**

After upgrading from Spring Batch 6.0.6 to 6.1.0, dependency injection fails for beans defined in a child application context created by AutomaticJobRegistrar and GenericApplicationContextFactory.

The parent application context contains the Spring Batch infrastructure. Each job configuration is loaded into a dedicated child application context using the deprecated modular job configuration infrastructure.

A step-scoped ItemReader is defined in the job child context and injected into another bean from the same child context. With Spring Batch 6.1.0, application context initialization fails with:
```
org.springframework.beans.factory.NoSuchBeanDefinitionException:
No bean named 'reader' available
```
The issue appears to be related to the LateBindingAutowireCandidateResolver introduced for @JobParameter support.
 
It seems that the delegated AutowireCandidateResolver remains associated with the application's root BeanFactory instead of the BeanFactory of the job child application context. Consequently, bean lookups performed during candidate resolution are executed against the root context.

**Environment**

- Spring Batch: 6.1.0
 - Last known working version: Spring Batch 6.0.6 
 - Java: 25
 - Build tool: Maven
 - Spring context configuration: Java-based configuration
 - Database: None required

**Steps to reproduce**

1.  Create a parent application context with @EnableBatchProcessing(modular = true).
2. Provide the JobRegistry required by AutomaticJobRegistrar:
```   
@Bean
JobRegistry jobRegistry() {
   return new MapJobRegistry();
}
```

3. Register a job configuration using GenericApplicationContextFactory:
```   
@Bean
InitializingBean registerJobContext(AutomaticJobRegistrar automaticJobRegistrar) {
   return () -> automaticJobRegistrar.addApplicationContextFactory(
            new GenericApplicationContextFactory( MyJobConfiguration.class));
}
```
 4. Define a step-scoped ItemReader in the job child context and inject it into another bean in the same context:
```
@Configuration(proxyBeanMethods = false)
static class MyJobConfiguration {

       @Bean
        public Job footballJob(JobRepository jobRepository, Step myStep) {
            return new JobBuilder("myJob", jobRepository)
                    .start(myStep)
                    .build();
        }

        @Bean
        public Step myStep(JobRepository jobRepository,
                           ItemReader<String> reader,
                           ItemWriter<String> writer) {
            return new StepBuilder(jobRepository)
                    .<String, String>chunk(10)
                    .reader(reader)
                    .writer(writer)
                    .build();
        }

        @Bean
        @StepScope
        ItemWriter<String> writer() {
            return chunk -> {
                // nothing
            };
        }

    @Bean
    @StepScope
    ItemReader<String> reader() {
        return () -> null;
    }
}
```
5. Start the parent application context with Spring Batch 6.1.0

**Expected behavior**

Beans defined in a job child application context should be resolved against the bean factory of that child context.

**Minimal Complete Reproducible example**

A minimal Maven project reproducing the issue is attached.

Run the failing test with:
`mvn clean test -Dspring-batch.version=6.1.0`
and the successful test with:
`mvn clean test -Dspring-batch.version=6.0.6`

[spring-batch-6.1-reproducer.zip](https://github.com/user-attachments/files/35159981/spring-batch-6.1-reproducer.zip)
