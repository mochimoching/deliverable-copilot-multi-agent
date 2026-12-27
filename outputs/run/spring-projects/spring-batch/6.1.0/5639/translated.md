*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:04:49に生成されました）*

# ChunkOrientedStepのスレッドが割り込まれると、未処理のアイテムを残したままCOMPLETEDで終了する

**Issue番号**: #5639
**状態**: closed | **作成者**: Adrastopoulos | **作成日**: 2026-11-03
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/5639

## 内容

**バグの説明**

`ChunkOrientedStep`（`StepBuilder.chunk(int)`で構築されるステップ）を実行しているスレッドが割り込まれると、ステップは次のチャンク境界で停止しますが、`COMPLETED`で終了するため、ジョブも`COMPLETED`で終了します。残りの入力は処理されることがなく、ジョブインスタンスは完了しているため再起動できません。同じリーダー、ライター、割り込みの条件で、`chunk(int, PlatformTransactionManager)`で構築した`TaskletStep`は`STOPPED`で終了し、再起動できます。

コンテナはシャットダウン時にワーカースレッドに割り込みます。たとえば、`DefaultMessageListenerContainer`は破棄されるときにリスナースレッドに割り込みます。そのため、このようなスレッド上で実行されるジョブは、入力の一部しか処理されていない状態で完了とマークされます。

原因（`main` (cacd319ec) 時点）：
- `doExecute`は`while (... moreItems() && !interrupted(stepExecution))`でループします（[ChunkOrientedStep.java#L448](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L448)）。
- `interrupted()`は割り込みポリシーの`JobInterruptedException`をキャッチし、ステップを停止としてマークせずに`true`を返します（[L825-L835](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L825-L835)）。
- `AbstractStep.execute`は、`isTerminateOnly()`が設定されている場合にのみ、`doExecute`の後で`JobInterruptedException`をスローします。それ以外の場合は、ステップを`COMPLETED`に更新します（[AbstractStep.java#L252-L265](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L252-L265)）。
- `TaskletStep`では同じポリシーの例外が伝播する（[TaskletStep.java#L282](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/tasklet/TaskletStep.java#L282)）ため、`AbstractStep`は`STOPPED`を記録します。

cacd319ec (#4431) では、アイテムの並行処理中の割り込みについては、`setTerminateOnly()`を呼び出すことで、すでに停止要求として扱っています（[L692-L699](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L692-L699)）。上記の逐次処理のパスは、依然として`COMPLETED`で終了します。

**環境**

- Spring Batch 6.0.6、および cacd319ec 時点の`main`（6.1.0-SNAPSHOT、ローカルでビルド）
- 6.0.6 では Spring Framework 7.0.10、`main`では 7.1.0-SNAPSHOT
- OpenJDK 26.0.2.1、H2 2.4.240
- `@EnableBatchProcessing`と`@EnableJdbcJobRepository`を使用、Spring Boot なし

**再現手順**

1. 同じ 1,000 アイテムの`ListItemReader`と、10 件のチャンクごとに 20 ms スピンするライターを使って、2 つのジョブを構築します。一方のステップは`chunk(10).transactionManager(tm)`（`ChunkOrientedStep`）、もう一方は`chunk(10, tm)`（`TaskletStep`）を使用します。
2. それぞれのジョブを、専用のスレッド上で`JobOperator.start`により開始します。
3. 300 ms 後にそのスレッドに割り込み、その後 join します。

**期待される動作**

`TaskletStep`がそうであるように、またリファレンスドキュメントの「Stopping a Job」で説明されているように、ステップとジョブが`STOPPED`で終了すること。そうすれば、インスタンスを最後のコミットから再起動できます。

実際の動作（6.0.6 と`main`で 5 回中 5 回発生。読み取り件数は実行ごとに異なります）：

```text
chunkOrientedJob: job=COMPLETED step=COMPLETED read=60 write=60 of 1000
taskletJob: job=STOPPED step=STOPPED read=110 write=110 of 1000
```

考えられる修正：割り込みポリシーが例外をスローしたときに、`interrupted()`が`true`を返す前に`stepExecution.setTerminateOnly()`を呼び出す（またはループの後で再スローする）ようにすれば、`AbstractStep`は他の種類のステップと同様に`STOPPED`を記録します。回避策としては、`ChunkOrientedStepBuilder.interruptionPolicy(...)`に、例外をスローする前に`stepExecution.setTerminateOnly()`を呼び出すポリシーを渡すことができます。

**最小限の完全な再現可能サンプル**

プロジェクトの MCVE テンプレートに基づいています。2 つの Java ファイルを、`src/main/java`と`src/test/java`の配下のパッケージ`org.springframework.batch`に配置し、次を実行します。

```shell
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration -DskipTests
mvn test
```

`mvn test`では、`interruptedChunkOrientedStepEndsStopped`が`expected: <STOPPED> but was: <COMPLETED>`で失敗し、`interruptedTaskletStepEndsStopped`は成功します。`main`に対して実行するには、`spring-batch-core`を`6.1.0-SNAPSHOT`に、`spring-test`を`7.1.0-SNAPSHOT`に設定し、`https://repo.spring.io/snapshot`リポジトリを追加します。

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
