# Step name is null when the step is not defined as a bean and not assigned a name

**Issue番号**: #5278
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-02-12
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5278

## 内容

The name of the step should default to the class name if the step is not defined as a bean, but it is currently `null`, see logs below:

```java
package org.springframework.batch.samples.helloworld;

import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;
import org.springframework.batch.core.job.Job;
import org.springframework.batch.core.job.JobExecution;
import org.springframework.batch.core.job.builder.JobBuilder;
import org.springframework.batch.core.job.parameters.JobParameters;
import org.springframework.batch.core.launch.JobOperator;
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.batch.core.step.Step;
import org.springframework.batch.core.step.builder.StepBuilder;
import org.springframework.batch.infrastructure.repeat.RepeatStatus;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@EnableBatchProcessing
public class HelloWorldJobConfiguration {

	public static void main(String[] args) throws Exception {
		ApplicationContext context = new AnnotationConfigApplicationContext(HelloWorldJobConfiguration.class);
		JobOperator jobOperator = context.getBean(JobOperator.class);
		Job job = context.getBean(Job.class);
		jobOperator.start(job, new JobParameters());
	}

	@Bean
	public Job job(JobRepository jobRepository) {
		Step step = new StepBuilder(jobRepository).tasklet((contribution, chunkContext) -> {
			System.out.println("Hello world!");
			return RepeatStatus.FINISHED;
		}).build();
		return new JobBuilder(jobRepository).start(step).build();
	}

}
```

prints:

```
07:47:25.970 [main] INFO  o.s.b.c.l.s.TaskExecutorJobLauncher - Job: [SimpleJob: [name=job]] launched with the following parameters: [{}]
07:47:25.973 [main] INFO  o.s.batch.core.job.SimpleStepHandler - Executing step: [null]
Hello world!
07:47:25.978 [main] INFO  o.s.batch.core.step.AbstractStep - Step: [null] executed in 4ms
07:47:25.979 [main] INFO  o.s.b.c.l.s.TaskExecutorJobLauncher - Job: [SimpleJob: [name=job]] completed with the following parameters: [{}] and the following status: [COMPLETED] in 5ms
```

EDIT:

This is more than cosmetic: with a JDBC-backed `JobRepository`, `SimpleJobRepository.createStepExecution()` rejects a null step name with an `IllegalArgumentException`, since `BATCH_STEP_EXECUTION.STEP_NAME` is `NOT NULL` - so affected jobs fail outright rather than merely logging "[null]".

## コメント

### コメント 1 by jaepar (2026-02-19)

@fmbenhassine Hi, I’d like to work on this issue.
Is anyone currently working on it? If not, may I take it?

### コメント 2 by therepanic (2026-02-19)

Hi, @jaepar. I started working on this the other day and will be rolling out the change sometime this evening, thanks.
