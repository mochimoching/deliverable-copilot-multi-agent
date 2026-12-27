# ChunkOrientedStep ends COMPLETED when its thread is interrupted, leaving items unprocessed

**Issue番号**: #5639
**状態**: closed | **作成者**: Adrastopoulos | **作成日**: 2026-11-03
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/5639

## 内容

**Bug description**

When the thread running a `ChunkOrientedStep` (the step built by `StepBuilder.chunk(int)`) is interrupted, the step stops at the next chunk boundary but ends `COMPLETED`, so the job also ends `COMPLETED`. The rest of the input is never processed, and the job instance can't be restarted because it's complete. With the same reader, writer and interrupt, a `TaskletStep` built with `chunk(int, PlatformTransactionManager)` ends `STOPPED` and can be restarted.

Containers interrupt their worker threads at shutdown. For example, `DefaultMessageListenerContainer` interrupts its listener threads when it's destroyed. So a job that runs on such a thread is marked complete with only part of its input processed.

Cause, at `main` (cacd319ec):
- `doExecute` loops `while (... moreItems() && !interrupted(stepExecution))` ([ChunkOrientedStep.java#L448](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L448)).
- `interrupted()` catches the interruption policy's `JobInterruptedException` and returns `true` without marking the step as stopped ([L825-L835](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L825-L835)).
- `AbstractStep.execute` raises `JobInterruptedException` after `doExecute` only if `isTerminateOnly()` is set; otherwise it upgrades the step to `COMPLETED` ([AbstractStep.java#L252-L265](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L252-L265)).
- In `TaskletStep` the same policy exception propagates ([TaskletStep.java#L282](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/tasklet/TaskletStep.java#L282)), so `AbstractStep` records `STOPPED`.

cacd319ec (#4431) already treats an interrupt during concurrent item processing as a stop request by calling `setTerminateOnly()` ([L692-L699](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L692-L699)). The sequential path above still ends `COMPLETED`.

**Environment**

- Spring Batch 6.0.6, and `main` at cacd319ec (6.1.0-SNAPSHOT, built locally)
- Spring Framework 7.0.10 with 6.0.6; 7.1.0-SNAPSHOT with `main`
- OpenJDK 26.0.2.1, H2 2.4.240
- `@EnableBatchProcessing` and `@EnableJdbcJobRepository`, no Spring Boot

**Steps to reproduce**

1. Build two jobs on the same 1,000-item `ListItemReader`, with a writer that spins for 20 ms per chunk of 10: one step with `chunk(10).transactionManager(tm)` (`ChunkOrientedStep`) and one with `chunk(10, tm)` (`TaskletStep`).
2. Start each job with `JobOperator.start` on its own thread.
3. Interrupt that thread after 300 ms, then join it.

**Expected behavior**

The step and the job end `STOPPED`, as the `TaskletStep` does and as "Stopping a Job" in the reference documentation describes. The instance can then be restarted from the last commit.

Actual, in 5 of 5 runs on 6.0.6 and on `main` (the read counts vary from run to run):

```text
chunkOrientedJob: job=COMPLETED step=COMPLETED read=60 write=60 of 1000
taskletJob: job=STOPPED step=STOPPED read=110 write=110 of 1000
```

A possible fix: when the interruption policy throws, have `interrupted()` call `stepExecution.setTerminateOnly()` before returning `true` (or rethrow after the loop), so `AbstractStep` records `STOPPED` as it does for the other step types. As a workaround, `ChunkOrientedStepBuilder.interruptionPolicy(...)` accepts a policy that calls `stepExecution.setTerminateOnly()` before it throws.

**Minimal Complete Reproducible example**

Based on the project's MCVE template. Put the two Java files under `src/main/java` and `src/test/java` in package `org.springframework.batch`, then run:

```shell
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration -DskipTests
mvn test
```

`mvn test` fails `interruptedChunkOrientedStepEndsStopped` with `expected: <STOPPED> but was: <COMPLETED>`; `interruptedTaskletStepEndsStopped` passes. To run against `main`, set `spring-batch-core` to `6.1.0-SNAPSHOT`, `spring-test` to `7.1.0-SNAPSHOT`, and add the `https://repo.spring.io/snapshot` repository.

<details><summary>pom.xml</summary>

```xml
<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <groupId>org.springframework.batch</groupId>
    <artifactId>spring-batch-mcve</artifactId>
    <version>1.0.0</version>
    <packaging>jar</packaging>

    <name>spring-batch-mcve</name>
    <description>Minimal example: ChunkOrientedStep ends COMPLETED when its thread is interrupted</description>

    <properties>
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    </properties>

    <dependencies>
        <dependency>
            <groupId>org.springframework.batch</groupId>
            <artifactId>spring-batch-core</artifactId>
            <version>6.0.6</version>
        </dependency>
        <dependency>
            <groupId>org.slf4j</groupId>
            <artifactId>slf4j-simple</artifactId>
            <version>2.0.17</version>
        </dependency>
        <dependency>
            <groupId>com.h2database</groupId>
            <artifactId>h2</artifactId>
            <version>2.4.240</version>
            <scope>runtime</scope>
        </dependency>

        <dependency>
            <groupId>org.springframework</groupId>
            <artifactId>spring-test</artifactId>
            <version>7.0.10</version>
        </dependency>
        <dependency>
            <groupId>org.junit.jupiter</groupId>
            <artifactId>junit-jupiter</artifactId>
            <version>6.0.1</version>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-compiler-plugin</artifactId>
                <version>3.14.1</version>
                <configuration>
                    <release>17</release>
                </configuration>
            </plugin>
        </plugins>
    </build>
</project>
```

</details>

<details><summary>MyBatchJobConfiguration.java</summary>

```java
package org.springframework.batch;

import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.IntStream;
import javax.sql.DataSource;
import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;
import org.springframework.batch.core.configuration.annotation.EnableJdbcJobRepository;
import org.springframework.batch.core.job.Job;
import org.springframework.batch.core.job.JobExecution;
import org.springframework.batch.core.job.builder.JobBuilder;
import org.springframework.batch.core.job.parameters.JobParameters;
import org.springframework.batch.core.launch.JobOperator;
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.batch.core.step.StepExecution;
import org.springframework.batch.core.step.builder.StepBuilder;
import org.springframework.batch.infrastructure.item.Chunk;
import org.springframework.batch.infrastructure.item.support.ListItemReader;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseBuilder;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseType;
import org.springframework.jdbc.support.JdbcTransactionManager;

@Configuration
@EnableBatchProcessing
@EnableJdbcJobRepository
public class MyBatchJobConfiguration {

    static final int ITEMS = 1000;

    @Bean
    public DataSource dataSource() {
        return new EmbeddedDatabaseBuilder().setType(EmbeddedDatabaseType.H2)
            .addScript("/org/springframework/batch/core/schema-h2.sql").generateUniqueName(true).build();
    }

    @Bean
    public JdbcTransactionManager transactionManager(DataSource dataSource) {
        return new JdbcTransactionManager(dataSource);
    }

    @Bean
    public Job chunkOrientedJob(JobRepository jobRepository, JdbcTransactionManager transactionManager) {
        return new JobBuilder("chunkOrientedJob", jobRepository)
            .start(new StepBuilder("chunkOrientedStep", jobRepository).<Integer, Integer>chunk(10)
                .transactionManager(transactionManager).reader(new ListItemReader<>(items()))
                .writer(MyBatchJobConfiguration::busy).build())
            .build();
    }

    @Bean
    @SuppressWarnings("removal")
    public Job taskletJob(JobRepository jobRepository, JdbcTransactionManager transactionManager) {
        return new JobBuilder("taskletJob", jobRepository)
            .start(new StepBuilder("taskletStep", jobRepository).<Integer, Integer>chunk(10, transactionManager)
                .reader(new ListItemReader<>(items())).writer(MyBatchJobConfiguration::busy).build())
            .build();
    }

    static List<Integer> items() {
        return IntStream.rangeClosed(1, ITEMS).boxed().toList();
    }

    static void busy(Chunk<? extends Integer> chunk) {
        long end = System.nanoTime() + 20_000_000L;
        while (System.nanoTime() < end) {
            Thread.onSpinWait();
        }
    }

    /** Starts the job on its own thread, interrupts that thread after 300 ms and returns the finished execution. */
    static JobExecution runAndInterrupt(JobOperator jobOperator, Job job) throws InterruptedException {
        AtomicReference<JobExecution> result = new AtomicReference<>();
        Thread runner = new Thread(() -> {
            try {
                result.set(jobOperator.start(job, new JobParameters()));
            }
            catch (Exception e) {
                throw new IllegalStateException(e);
            }
        }, job.getName());
        runner.start();
        Thread.sleep(300);
        runner.interrupt();
        runner.join();
        return result.get();
    }

    public static void main(String[] args) throws Exception {
        try (var context = new AnnotationConfigApplicationContext(MyBatchJobConfiguration.class)) {
            JobOperator jobOperator = context.getBean(JobOperator.class);
            for (String name : List.of("chunkOrientedJob", "taskletJob")) {
                JobExecution execution = runAndInterrupt(jobOperator, context.getBean(name, Job.class));
                StepExecution step = execution.getStepExecutions().iterator().next();
                System.out.printf("%s: job=%s step=%s read=%d write=%d of %d%n", name, execution.getStatus(),
                    step.getStatus(), step.getReadCount(), step.getWriteCount(), ITEMS);
            }
        }
    }

}
```

</details>

<details><summary>MyBatchJobTest.java</summary>

```java
package org.springframework.batch;

import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

import org.springframework.batch.core.BatchStatus;
import org.springframework.batch.core.job.Job;
import org.springframework.batch.core.launch.JobOperator;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;

@SpringJUnitConfig(MyBatchJobConfiguration.class)
public class MyBatchJobTest {

    @Autowired
    private JobOperator jobOperator;

    @Autowired
    @Qualifier("chunkOrientedJob")
    private Job chunkOrientedJob;

    @Autowired
    @Qualifier("taskletJob")
    private Job taskletJob;

    @Test
    void interruptedTaskletStepEndsStopped() throws Exception {
        Assertions.assertEquals(BatchStatus.STOPPED,
            MyBatchJobConfiguration.runAndInterrupt(jobOperator, taskletJob).getStatus());
    }

    @Test
    void interruptedChunkOrientedStepEndsStopped() throws Exception {
        Assertions.assertEquals(BatchStatus.STOPPED,
            MyBatchJobConfiguration.runAndInterrupt(jobOperator, chunkOrientedJob).getStatus());
    }

}
```

</details>

