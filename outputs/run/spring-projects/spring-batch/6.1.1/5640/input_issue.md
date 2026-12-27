# JobOperator.stop closes the running step's step-scoped reader, so a restart re-reads committed items

**Issue番号**: #5640
**状態**: closed | **作成者**: Adrastopoulos | **作成日**: 2026-11-03
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5640

## 内容

**Bug description**

`SimpleJobOperator.stop(JobExecution)`, called from another thread while a chunk step is running, destroys that step's `@StepScope` beans while the step thread is still using them. A step-scoped `AbstractItemCountingItemStreamItemReader` is closed, which resets its count to 0, and the step thread saves `read.count=0` with its next commit. The step ends `STOPPED` with 100 items committed, but a restart starts again from the first item and writes those 100 items a second time.

This affects the documented stop path ("Stopping a Job" in the reference documentation) and `JobExecutionShutdownHook`, which calls the same `stop`.

Cause, at `main` (cacd319ec):
1. For each running step that is a `StoppableStep`, `stop` calls `StepSynchronizationManager.register(stepExecution)`, then `stoppableStep.stop(...)`, then `StepSynchronizationManager.release()` ([SimpleJobOperator.java#L378-L382](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L378-L382)). The `StoppableTasklet` branch does the same ([L370-L374](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L370-L374)).
2. Step contexts are kept per execution in a shared map ([SynchronizationManagerSupport.java#L60](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L60), [L83-L90](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L83-L90)), and `StepExecution` equality is by id ([Entity.java#L94](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/Entity.java#L94)). So the copy loaded from the repository maps to the running step's own context.
3. `release()` is documented as the "deep" close for an execution that is ending ([SynchronizationManagerSupport.java#L143-L158](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L143-L158)). It runs the step scope's destruction callbacks ([StepContext.java#L165](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/StepContext.java#L165)), which close the reader.
4. `AbstractItemCountingItemStreamItemReader.close()` sets `currentItemCount = 0` ([L136-L138](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/AbstractItemCountingItemStreamItemReader.java#L136-L138)), and the step's next update saves it.

The open PRs for #5308 (#5442 and #5448) both keep the `register`/`release()` pair around `stop(...)`, so they don't change this.

**Environment**

- Spring Batch 6.0.6, and `main` at cacd319ec (6.1.0-SNAPSHOT, built locally)
- Spring Framework 7.0.10 with 6.0.6; 7.1.0-SNAPSHOT with `main`
- OpenJDK 26.0.2.1, H2 2.4.240
- `@EnableBatchProcessing` and `@EnableJdbcJobRepository`, no Spring Boot

**Steps to reproduce**

1. Build one chunk step (`chunk(10)`) with a `@StepScope` reader that extends `AbstractItemCountingItemStreamItemReader` (1,000 items, name `reader`), and a writer that records its items.
2. Start the job with `JobOperator.start` on a thread named `job-thread`.
3. When the writer has written 100 items, it waits until `stop` has returned. The latch only fixes the timing so the example is deterministic: `stop` arrives while a chunk is being processed, which is the usual case for chunks that take time.
4. Call `jobOperator.stop(jobRepository.getLastJobExecution("job", parameters))` from `main`, then let the writer continue.
5. Join the thread, read the saved step execution context, then call `jobOperator.restart(...)` and count the items written.

**Expected behavior**

- The reader is closed once, by the step thread, when the step ends.
- The saved `reader.read.count` is 100.
- The restart writes items 101 to 1000.

Actual, the same in 5 of 5 runs on 6.0.6 and on `main`. The reader's `doClose` prints the closing thread:

```text
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
reader closed on thread job-thread
reader closed on thread job-thread
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
first run: job=STOPPED committed=100 saved reader.read.count=0
restart: job=COMPLETED first item=1 items written=1000 duplicates=100
```

Without the latch, when `stop` is called after polling for 100 written items, the outcome depends on timing. In 5 runs on `main`: 2 saved `read.count=0`, 1 ended `FAILED`, and 2 were not affected because the step had already ended before `release()` ran.

A possible fix: in `stop`, end the registration with `StepSynchronizationManager.close()` instead of `release()`, because the step execution isn't ending on the calling thread. The step thread releases its own context when the step returns.

**Minimal Complete Reproducible example**

Based on the project's MCVE template. Put the two Java files under `src/main/java` and `src/test/java` in package `org.springframework.batch`, then run:

```shell
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration -DskipTests
mvn test
```

`mvn test` fails `restartAfterStopResumesAfterTheLastCommittedItem` with `saved reader.read.count ==> expected: <100> but was: <0>`. To run against `main`, set `spring-batch-core` to `6.1.0-SNAPSHOT`, `spring-test` to `7.1.0-SNAPSHOT`, and add the `https://repo.spring.io/snapshot` repository.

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
    <description>Minimal example: JobOperator.stop closes the running step-scoped reader, so a restart re-reads from the first item</description>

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

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.atomic.AtomicReference;
import javax.sql.DataSource;
import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;
import org.springframework.batch.core.configuration.annotation.EnableJdbcJobRepository;
import org.springframework.batch.core.configuration.annotation.StepScope;
import org.springframework.batch.core.job.Job;
import org.springframework.batch.core.job.JobExecution;
import org.springframework.batch.core.job.builder.JobBuilder;
import org.springframework.batch.core.job.parameters.JobParameters;
import org.springframework.batch.core.launch.JobOperator;
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.batch.core.step.Step;
import org.springframework.batch.core.step.builder.StepBuilder;
import org.springframework.batch.infrastructure.item.support.AbstractItemCountingItemStreamItemReader;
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

    static final List<Integer> written = Collections.synchronizedList(new ArrayList<>());

    static volatile CountDownLatch hundredWritten;

    static volatile CountDownLatch stopReturned;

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
    @StepScope
    public CountingReader reader() {
        return new CountingReader();
    }

    @Bean
    public Step step(JobRepository jobRepository, JdbcTransactionManager transactionManager, CountingReader reader) {
        return new StepBuilder("step", jobRepository).<Integer, Integer>chunk(10).transactionManager(transactionManager)
            .reader(reader).writer(chunk -> {
                written.addAll(chunk.getItems());
                if (written.size() == 100 && hundredWritten.getCount() > 0) {
                    hundredWritten.countDown();
                    stopReturned.await();
                }
                long end = System.nanoTime() + 20_000_000L;
                while (System.nanoTime() < end) {
                    Thread.onSpinWait();
                }
            }).build();
    }

    @Bean
    public Job job(JobRepository jobRepository, Step step) {
        return new JobBuilder("job", jobRepository).start(step).build();
    }

    public static class CountingReader extends AbstractItemCountingItemStreamItemReader<Integer> {

        public CountingReader() {
            setName("reader");
            setMaxItemCount(ITEMS);
        }

        @Override
        protected Integer doRead() {
            return getCurrentItemCount();
        }

        @Override
        protected void doOpen() {
        }

        @Override
        protected void doClose() {
            System.out.println("reader closed on thread " + Thread.currentThread().getName());
        }

    }

    record Outcome(JobExecution stopped, Object savedReadCount, int committed, JobExecution restarted, int firstItemOnRestart,
                   int writtenOnRestart) {

        int duplicates() {
            return committed + writtenOnRestart - ITEMS;
        }

    }

    /** Stops the running job from the calling thread once 100 items are written, then restarts it. */
    static Outcome stopThenRestart(JobOperator jobOperator, JobRepository jobRepository, Job job) throws Exception {
        written.clear();
        hundredWritten = new CountDownLatch(1);
        stopReturned = new CountDownLatch(1);
        JobParameters parameters = new JobParameters();
        AtomicReference<JobExecution> result = new AtomicReference<>();
        Thread runner = new Thread(() -> {
            try {
                result.set(jobOperator.start(job, parameters));
            }
            catch (Exception e) {
                throw new IllegalStateException(e);
            }
        }, "job-thread");
        runner.start();
        hundredWritten.await();
        jobOperator.stop(jobRepository.getLastJobExecution("job", parameters));
        stopReturned.countDown();
        runner.join();
        JobExecution stopped = result.get();
        Object savedReadCount = jobRepository.getLastStepExecution(stopped.getJobInstance(), "step")
            .getExecutionContext().get("reader.read.count");
        int committed = written.size();
        written.clear();
        JobExecution restarted = jobOperator.restart(stopped);
        return new Outcome(stopped, savedReadCount, committed, restarted, written.get(0), written.size());
    }

    public static void main(String[] args) throws Exception {
        try (var context = new AnnotationConfigApplicationContext(MyBatchJobConfiguration.class)) {
            Outcome outcome = stopThenRestart(context.getBean(JobOperator.class), context.getBean(JobRepository.class),
                context.getBean(Job.class));
            System.out.printf("first run: job=%s committed=%d saved reader.read.count=%s%n", outcome.stopped().getStatus(),
                outcome.committed(), outcome.savedReadCount());
            System.out.printf("restart: job=%s first item=%d items written=%d duplicates=%d%n",
                outcome.restarted().getStatus(), outcome.firstItemOnRestart(), outcome.writtenOnRestart(),
                outcome.duplicates());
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
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;

@SpringJUnitConfig(MyBatchJobConfiguration.class)
public class MyBatchJobTest {

    @Autowired
    private JobOperator jobOperator;

    @Autowired
    private JobRepository jobRepository;

    @Autowired
    private Job job;

    @Test
    void restartAfterStopResumesAfterTheLastCommittedItem() throws Exception {
        MyBatchJobConfiguration.Outcome outcome = MyBatchJobConfiguration.stopThenRestart(jobOperator, jobRepository, job);

        Assertions.assertEquals(BatchStatus.STOPPED, outcome.stopped().getStatus());
        Assertions.assertEquals(outcome.committed(), outcome.savedReadCount(), "saved reader.read.count");
        Assertions.assertEquals(outcome.committed() + 1, outcome.firstItemOnRestart(), "first item on restart");
        Assertions.assertEquals(0, outcome.duplicates(), "items written twice");
    }

}
```

</details>

