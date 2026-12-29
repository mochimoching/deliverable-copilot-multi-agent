*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 23:39:35に生成されました）*

# ステップがBeanとして定義されておらず、名前も割り当てられていない場合にステップ名がnullになる

**Issue番号**: #5278
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-02-12
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5278

## 内容

ステップがBeanとして定義されていない場合、ステップの名前はデフォルトでクラス名になるべきですが、現在は`null`になっています。以下のログを参照してください:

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

出力は次のとおりです:

```
07:47:25.970 [main] INFO  o.s.b.c.l.s.TaskExecutorJobLauncher - Job: [SimpleJob: [name=job]] launched with the following parameters: [{}]
07:47:25.973 [main] INFO  o.s.batch.core.job.SimpleStepHandler - Executing step: [null]
Hello world!
07:47:25.978 [main] INFO  o.s.batch.core.step.AbstractStep - Step: [null] executed in 4ms
07:47:25.979 [main] INFO  o.s.b.c.l.s.TaskExecutorJobLauncher - Job: [SimpleJob: [name=job]] completed with the following parameters: [{}] and the following status: [COMPLETED] in 5ms
```

編集:

これは単なる見た目の問題ではありません。JDBCベースの`JobRepository`を使用する場合、`BATCH_STEP_EXECUTION.STEP_NAME`が`NOT NULL`であるため、`SimpleJobRepository.createStepExecution()`はnullのステップ名を`IllegalArgumentException`で拒否します。そのため、影響を受けるジョブは、単に「[null]」とログに出力されるだけでなく、完全に失敗します。

## コメント

### コメント 1 by jaepar (2026-02-19)

@fmbenhassine こんにちは。この課題に取り組みたいと思っています。
現在、どなたか取り組んでいる方はいますか？いなければ、私が担当してもよいでしょうか？

### コメント 2 by therepanic (2026-02-19)

こんにちは、@jaepar さん。先日この課題に着手しており、今晩中には変更を公開する予定です。よろしくお願いします。
