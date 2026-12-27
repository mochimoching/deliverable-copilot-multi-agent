*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:19:31に生成されました）*

# JobOperator.stopが実行中のステップのステップスコープのリーダーをクローズするため、再起動時にコミット済みのアイテムが再度読み込まれる

**Issue番号**: #5640
**状態**: closed | **作成者**: Adrastopoulos | **作成日**: 2026-11-03
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5640

## 内容

**バグの説明**

チャンクステップの実行中に別のスレッドから`SimpleJobOperator.stop(JobExecution)`を呼び出すと、ステップのスレッドがまだ使用しているにもかかわらず、そのステップの`@StepScope` Beanが破棄されます。ステップスコープの`AbstractItemCountingItemStreamItemReader`がクローズされてカウントが0にリセットされ、ステップのスレッドは次のコミットで`read.count=0`を保存します。ステップは100アイテムがコミットされた状態で`STOPPED`として終了しますが、再起動すると最初のアイテムからやり直しとなり、その100アイテムが二重に書き込まれます。

これは、ドキュメントに記載されている停止方法（リファレンスドキュメントの「Stopping a Job」）と、同じ`stop`を呼び出す`JobExecutionShutdownHook`に影響します。

原因（`main` (cacd319ec) 時点）:
1. `StoppableStep`である実行中の各ステップに対して、`stop`は`StepSynchronizationManager.register(stepExecution)`、`stoppableStep.stop(...)`、`StepSynchronizationManager.release()`の順に呼び出します（[SimpleJobOperator.java#L378-L382](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L378-L382)）。`StoppableTasklet`の分岐も同じ処理を行います（[L370-L374](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L370-L374)）。
2. ステップコンテキストは実行ごとに共有マップで保持され（[SynchronizationManagerSupport.java#L60](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L60)、[L83-L90](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L83-L90)）、`StepExecution`の等価性はidによって判定されます（[Entity.java#L94](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/Entity.java#L94)）。そのため、リポジトリから読み込まれたコピーは、実行中のステップ自身のコンテキストに対応付けられます。
3. `release()`は、終了しようとしている実行に対する「深い」（"deep"）クローズとしてドキュメントに記載されています（[SynchronizationManagerSupport.java#L143-L158](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L143-L158)）。このメソッドはステップスコープの破棄コールバックを実行し（[StepContext.java#L165](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/StepContext.java#L165)）、それによってリーダーがクローズされます。
4. `AbstractItemCountingItemStreamItemReader.close()`は`currentItemCount = 0`を設定し（[L136-L138](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/AbstractItemCountingItemStreamItemReader.java#L136-L138)）、ステップの次の更新でその値が保存されます。

[#5308](https://github.com/spring-projects/spring-batch/issues/5308) に対するオープン中のPR（[#5442](https://github.com/spring-projects/spring-batch/issues/5442) と [#5448](https://github.com/spring-projects/spring-batch/issues/5448)）は、どちらも`stop(...)`を囲む`register`/`release()`のペアを維持しているため、この問題は変わりません。

**環境**

- Spring Batch 6.0.6、および cacd319ec 時点の`main`（6.1.0-SNAPSHOT、ローカルでビルド）
- 6.0.6 では Spring Framework 7.0.10、`main`では 7.1.0-SNAPSHOT
- OpenJDK 26.0.2.1、H2 2.4.240
- `@EnableBatchProcessing`と`@EnableJdbcJobRepository`を使用、Spring Boot は不使用

**再現手順**

1. `AbstractItemCountingItemStreamItemReader`を継承した`@StepScope`のリーダー（1,000アイテム、名前は`reader`）と、アイテムを記録するライターを持つチャンクステップ（`chunk(10)`）を1つ構築します。
2. `job-thread`という名前のスレッドで、`JobOperator.start`を使ってジョブを開始します。
3. ライターは100アイテムを書き込んだ時点で、`stop`が戻るまで待機します。ラッチは、例が決定的になるようにタイミングを固定しているだけです。`stop`はチャンクの処理中に到着しますが、これは時間のかかるチャンクでは通常のケースです。
4. `main`から`jobOperator.stop(jobRepository.getLastJobExecution("job", parameters))`を呼び出し、その後ライターを続行させます。
5. スレッドをjoinし、保存されたステップの実行コンテキストを読み取ってから、`jobOperator.restart(...)`を呼び出し、書き込まれたアイテムを数えます。

**期待される動作**

- リーダーは、ステップの終了時に、ステップのスレッドによって1回だけクローズされる。
- 保存された`reader.read.count`が100である。
- 再起動時にアイテム101から1000までが書き込まれる。

実際の動作は次のとおりで、6.0.6 と`main`のいずれでも5回中5回とも同じ結果でした。リーダーの`doClose`は、クローズを行ったスレッドを出力します。

```text
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
reader closed on thread job-thread
reader closed on thread job-thread
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
reader closed on thread org.springframework.batch.MyBatchJobConfiguration.main()
first run: job=STOPPED committed=100 saved reader.read.count=0
restart: job=COMPLETED first item=1 items written=1000 duplicates=100
```

ラッチを使わず、100アイテムが書き込まれたことをポーリングで確認してから`stop`を呼び出した場合、結果はタイミングに依存します。`main`での5回の実行では、2回は`read.count=0`が保存され、1回は`FAILED`で終了し、2回は`release()`の実行前にステップがすでに終了していたため影響を受けませんでした。

考えられる修正: ステップ実行は呼び出し元のスレッドで終了するわけではないため、`stop`では`release()`の代わりに`StepSynchronizationManager.close()`で登録を終了します。ステップのスレッドは、ステップが戻るときに自身のコンテキストを解放します。

**最小限の完全な再現可能な例**

プロジェクトのMCVEテンプレートに基づいています。2つのJavaファイルを`src/main/java`と`src/test/java`のパッケージ`org.springframework.batch`に配置し、次を実行してください。

```shell
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration -DskipTests
mvn test
```

`mvn test`では、`restartAfterStopResumesAfterTheLastCommittedItem`が`saved reader.read.count ==> expected: <100> but was: <0>`で失敗します。`main`に対して実行するには、`spring-batch-core`を`6.1.0-SNAPSHOT`に、`spring-test`を`7.1.0-SNAPSHOT`に設定し、`https://repo.spring.io/snapshot`リポジトリを追加してください。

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
