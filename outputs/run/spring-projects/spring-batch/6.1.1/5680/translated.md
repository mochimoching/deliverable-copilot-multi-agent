*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:47:34に生成されました）*

# 6.0.6以降、ジョブスコープのステップがフロー開始前にインスタンス化され、jobExecutionContextの遅延バインディングが機能しなくなる

**Issue番号**: #5680
**状態**: closed | **作成者**: TDesjardins | **作成日**: 2026-11-25
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5680

## 内容

## バグの説明

6.0.6以降、`FlowJob#doExecute`はフローの開始前に`warnOnDuplicateStepNames()`を呼び出します。ステップ名を収集するために、ネストしたフローも含め、フローのすべてのステップに対して`getName()`を呼び出します。`@JobScope`のステップの場合、この呼び出しはスコープ付きプロキシを経由し、ターゲットBeanを即座に作成します。

その結果、`#{jobExecutionContext[...]}`から値を取得する`@JobScope`のステップは、先行するステップがその値を格納する前の、ジョブの開始時に構築されるようになりました。値は`null`としてインジェクションされます。その後、Beanはジョブスコープにキャッシュされるため、重複チェックの間だけでなく、後でステップが実行されるときも`null`のままになります。

6.0.5では同じジョブが動作します。ジョブスコープのステップは、フローがそのステップに到達したときにのみ作成されていました。

## 環境

- - Spring Batch 6.0.6および6.1.0(Spring Framework 7.1.0使用)、6.0.5では動作する
- Spring FrameworkはSpring Boot 4.1.2で管理されるバージョン
- Java 21
- `@EnableBatchProcessing`のデフォルトのインフラストラクチャ(`ResourcelessJobRepository`)

## 再現手順

以下のテストは6.0.5では成功し、6.0.6では失敗します。必要なのは`spring-batch-core`とJUnit Jupiterだけです。

```java
package example;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.Objects;

import org.junit.jupiter.api.Test;
import org.springframework.batch.core.BatchStatus;
import org.springframework.batch.core.configuration.annotation.EnableBatchProcessing;
import org.springframework.batch.core.configuration.annotation.JobScope;
import org.springframework.batch.core.job.Job;
import org.springframework.batch.core.job.JobExecution;
import org.springframework.batch.core.job.builder.JobBuilder;
import org.springframework.batch.core.job.parameters.JobParameters;
import org.springframework.batch.core.launch.JobOperator;
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.batch.core.step.Step;
import org.springframework.batch.core.step.builder.StepBuilder;
import org.springframework.batch.infrastructure.repeat.RepeatStatus;
import org.springframework.batch.infrastructure.support.transaction.ResourcelessTransactionManager;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.transaction.PlatformTransactionManager;

class JobScopeLateBindingTest {

    @Test
    void jobScopedStepSeesValueStoredByPreviousStep() throws Exception {

        try(AnnotationConfigApplicationContext context = new AnnotationConfigApplicationContext(ReproducerConfiguration.class)) {

            JobOperator jobOperator = context.getBean(JobOperator.class);
            Job job = context.getBean("job", Job.class);

            JobExecution jobExecution = jobOperator.start(job, new JobParameters());

            assertEquals(BatchStatus.COMPLETED, jobExecution.getStatus(), () -> "Failures: " + jobExecution.getAllFailureExceptions());

        }

    }

    @Configuration
    @EnableBatchProcessing
    static class ReproducerConfiguration {

        @Bean
        PlatformTransactionManager transactionManager() {
            return new ResourcelessTransactionManager();
        }

        @Bean
        Job job(JobRepository jobRepository, Step producerStep, Step consumerStep) {
            return new JobBuilder("job", jobRepository)
                    .flow(producerStep)
                    .next(consumerStep)
                    .end()
                    .build();
        }

        @Bean
        Step producerStep(JobRepository jobRepository, PlatformTransactionManager transactionManager) {
            return new StepBuilder("producerStep", jobRepository)
                    .tasklet((contribution, chunkContext) -> {
                        contribution.getStepExecution().getJobExecution().getExecutionContext().put("value", "hello");
                        return RepeatStatus.FINISHED;
                    }, transactionManager)
                    .build();
        }

        @Bean
        @JobScope
        Step consumerStep(@Value("#{jobExecutionContext['value']}") String value, JobRepository jobRepository,
                PlatformTransactionManager transactionManager) {
            Objects.requireNonNull(value, "value must be set by producerStep");
            return new StepBuilder("consumerStep", jobRepository)
                    .tasklet((contribution, chunkContext) -> RepeatStatus.FINISHED, transactionManager)
                    .build();
        }

    }

}
```

## 期待される動作

6.0.5と同様に、フローが`consumerStep`に到達したときに`consumerStep`が作成され、`value`は`"hello"`となり、ジョブが完了します。

## 実際の動作

`producerStep`の実行前に`warnOnDuplicateStepNames()`によって`consumerStep`が作成され、`value`は`null`となり、ジョブが失敗します。`requireNonNull`がなければ、ステップは`null`で構築され、ジョブ実行全体を通してその値を保持し続けます。

```
org.springframework.beans.factory.BeanCreationException: Error creating bean with name 'scopedTarget.consumerStep' defined in example.JobScopeLateBindingTest$ReproducerConfiguration: Failed to instantiate [org.springframework.batch.core.step.Step]: Factory method 'consumerStep' threw exception with message: value must be set by producerStep
	at org.springframework.beans.factory.support.ConstructorResolver.instantiate(ConstructorResolver.java:657)
	...
	at org.springframework.batch.core.scope.JobScope.get(JobScope.java:107)
	at org.springframework.beans.factory.support.AbstractBeanFactory.doGetBean(AbstractBeanFactory.java:369)
	at org.springframework.beans.factory.support.AbstractBeanFactory.getBean(AbstractBeanFactory.java:196)
	at org.springframework.aop.target.SimpleBeanTargetSource.getTarget(SimpleBeanTargetSource.java:35)
	at org.springframework.aop.framework.JdkDynamicAopProxy.invoke(JdkDynamicAopProxy.java:199)
	at jdk.proxy2/jdk.proxy2.$Proxy38.getName(Unknown Source)
	at org.springframework.batch.core.job.flow.support.state.StepState.getStepNames(StepState.java:85)
	at org.springframework.batch.core.job.flow.FlowJob.findSteps(FlowJob.java:128)
	at org.springframework.batch.core.job.flow.FlowJob.findDuplicateStepNames(FlowJob.java:93)
	at org.springframework.batch.core.job.flow.FlowJob.warnOnDuplicateStepNames(FlowJob.java:78)
	at org.springframework.batch.core.job.flow.FlowJob.doExecute(FlowJob.java:171)
	at org.springframework.batch.core.job.AbstractJob.execute(AbstractJob.java:295)
	at org.springframework.batch.core.launch.support.TaskExecutorJobLauncher$1.run(TaskExecutorJobLauncher.java:207)
	...
Caused by: java.lang.NullPointerException: value must be set by producerStep
	at java.base/java.util.Objects.requireNonNull(Objects.java:259)
	at example.JobScopeLateBindingTest$ReproducerConfiguration.consumerStep(JobScopeLateBindingTest.java:81)
```

## 補足

- `doExecute`内のコメント(「ジョブ/ステップスコープのステップの名前は、スコープがアクティブになって初めて解決できるため、実行時に行う」)からは、ここでスコープ付きステップを解決することは意図的だったと考えられます。副作用としてそれらを作成してしまうことが、`jobExecutionContext`の遅延バインディングを壊している部分です。
- このチェックは6.1.0で [#3757](https://github.com/spring-projects/spring-batch/issues/3757) のために追加され、6.0.xにバックポートされました(ラベル`for: backport-to-6.0.x`)。パッチリリースにおいて、警告を出すだけのチェックがBeanの作成タイミングを変えてしまうのは、予想外の動作変更です。
- 考えられる方向性: スコープ付きステップではチェックをスキップする(またはターゲットをインスタンス化せずに名前を解決する)、6.0.xではチェックをオプトインにする、あるいはフローの終了後にチェックを実行する。

私たちは、値を`@JobScope`のステップにインジェクションする代わりに、実行時にタスクレット内で読み取ることで回避しました。私たちはそのパターンで問題ありませんが、ジョブスコープのステップでの遅延バインディングに依存している他のユーザーは、パッチアップグレード後に同じ障害に遭遇するでしょう。

## コメント

### コメント 1 by thxwelchs (2026-11-26)

この件について [#5682](https://github.com/spring-projects/spring-batch/issues/5682) を作成しました。重複ステップ名のチェックでスコープ付きステップをスキップするため、6.0.5と同様に、ジョブスコープのステップはフローが到達したときにのみ作成されます。

[#5681](https://github.com/spring-projects/spring-batch/issues/5681) は別のアプローチを取っており、フローの後にチェックを実行します。PRの説明には、そのアプローチでは実行されなかった分岐のスコープ付きステップが依然として作成される可能性があると私が考えるケースを記載しています。どちらの方向性でも、お好みのほうに喜んで合わせます。


### コメント 2 by quaff (2026-11-26)

> この件について [#5682](https://github.com/spring-projects/spring-batch/pull/5682) を作成しました。重複ステップ名のチェックでスコープ付きステップをスキップします

それでは機能が壊れます。


### コメント 3 by thxwelchs (2026-11-26)

フィードバックありがとうございます。[#5682](https://github.com/spring-projects/spring-batch/issues/5682) を作成したときは、ここでの主な問題はリグレッション、つまり6.0.5で動作していたジョブで遅延バインディングされる値がnullになることだと考えていました。そのため、6.0.5の動作を取り戻せる、見つけられた中で最小の変更を選びました。また、スコープ付きステップに対する警告を諦めることは、そのためであれば許容できると考えました。それらのステップについてログメッセージが出なくなるだけで、他はすべてこれまでどおり動作するからです。

とはいえ、スコープ付きステップ間の重複が対象から漏れるというご指摘はもっともで、それは [#3757](https://github.com/spring-projects/spring-batch/issues/3757) の目的の一部でした。両方を維持する方法があるかもしれないと考えています。スコープ付きステップの名前を取得するとそのステップが作成されてしまうので、チェックを2つに分割できます。

- スコープなしのステップは、現在と同様にジョブの開始時にチェックする(すべての分岐とネストしたフロー)
- スコープ付きステップは、フローが到達していずれにせよ作成されるときに、それまでに確認されたステップ名と照合してチェックする

これにより、遅延バインディングは引き続き機能し、実際に実行されるスコープ付きステップ間の重複は引き続き報告され、実行されない分岐のスコープ付きステップは作成されません。残る抜けは、決して実行されない分岐にあるスコープ付きステップですが、それらを作成せずに名前を取得する方法は見当たりません。また、この警告はリスタートに関するものであり、リスタートでは実行されたステップだけが参照されます。

これが妥当であれば、この方向で [#5682](https://github.com/spring-projects/spring-batch/issues/5682) を更新します。他のアイデアも歓迎します。


### コメント 4 by fmbenhassine (2026-11-26)

ご報告ありがとうございます、@TDesjardins さん。これはリグレッションであり、6.0.xへのバックポートによるこの副作用は意図したものではありませんでした。申し訳ありません。このケースを検出できなかった理由は、`jobExecutionContext`を遅延バインディングするジョブスコープのステップがテストスイートにないためです(代わりに、通常のステップとステップスコープのコンポーネントを使うことを推奨しています。[#3900](https://github.com/spring-projects/spring-batch/issues/3900) を参照)。とはいえ、このリグレッションは修正する必要があるため、次のリリースに予定しました。

@quaff さん、@thxwelchs さん、フォローアップとPRをありがとうございます!どちらのPRもこの課題を修正しますが、それぞれに制限があることがわかりました。

- [#5681](https://github.com/spring-projects/spring-batch/issues/5681) は、実行されない分岐のスコープ付きステップを作成し、その作成で例外がスローされると、フローが完了した後にジョブが`FAILED`で終了します。
- [#5682](https://github.com/spring-projects/spring-batch/issues/5682) は、スコープ付きステップについて6.0.5の動作を復元しますが、スコープ付きステップが関わる重複の報告も行われなくなります。これは [#3757](https://github.com/spring-projects/spring-batch/issues/3757) の目的の一部でした。

両方を組み合わせたようなものが必要だと思います。そして、@thxwelchs さんが提案した分割に同意します。

- スコープなしのステップは、現在と同様に、すべての分岐とネストしたフローを含めて、ジョブの開始時にチェックする必要があります。
- スコープ付きステップは、フローが到達していずれにせよ作成されるときに、それまでに確認されたステップ名と照合してチェックする必要があります。チェック自体がスコープ付きステップを作成することは決してあってはなりません。
- 決して実行されない分岐にあるスコープ付きステップは名前が解決されることがないため、そこでの重複は報告できません。これは想定どおりです。

この制限を除けば、警告はスコープ付きステップとスコープなしのステップで同じように動作する必要があります。

テストについては、少なくとも次のケースをカバーする必要があると思います。フロージョブでの`jobExecutionContext`の遅延バインディング、実行されない分岐のスコープ付きステップが作成されないこと、そしてスコープ付きステップ間(またはスコープ付きステップとスコープなしのステップの間)の重複が報告されることです。また、チェックでの失敗によってジョブが失敗することがないようにする必要もあります。

1つのPR(どちらでも構いません)にまとめるよう調整していただけますか?そうでなければ、私が変更を担当し、お二人を共同作成者として追加します。

### コメント 5 by thxwelchs (2026-11-27)

詳細なレビューをありがとうございます、@fmbenhassine さん。その計画で問題ありません。このアプローチで [#5682](https://github.com/spring-projects/spring-batch/issues/5682) を更新し、挙げていただいたケースをカバーします。

@quaff さん、スコープ付きステップのチェックが抜けていることに気づいていただきありがとうございます。最終的な変更は実質的に両方のPRを組み合わせたものなので、よろしければ共同作成者として追加させてください。更新内容をレビューしていただけるのも大歓迎です。


### コメント 6 by quaff (2026-11-27)

GH-5681 はクローズして @thxwelchs さんに任せますが、私の考えは異なります。

> スコープなしのステップは、現在と同様に、すべての分岐とネストしたフローを含めて、ジョブの開始時にチェックする必要があります。

これは本当に必要ですか?複雑さが増し、コードが読みにくくなります。

> スコープ付きステップは、フローが到達していずれにせよ作成されるときに、それまでに確認されたステップ名と照合してチェックする必要があります。チェック自体がスコープ付きステップを作成することは決してあってはなりません。

スコープ付きかどうかにかかわらず、フローが到達したときにステップをチェックすれば十分だと思います。

<del>また、GH-5681 の統合テストも含めるべきです。</del>


### コメント 7 by fmbenhassine (2026-11-27)

@quaff さん、迅速なフォローアップをありがとうございます!

> > スコープなしのステップは、現在と同様に、すべての分岐とネストしたフローを含めて、ジョブの開始時にチェックする必要があります。
> 
> これは本当に必要ですか?複雑さが増し、コードが読みにくくなります。

必要だと思います。それがそもそも [#3757](https://github.com/spring-projects/spring-batch/issues/3757) の目標だったからです。つまり、決して実行されない可能性のある分岐も含め、フローのすべてのステップについて、ジョブの実行前にユーザーに警告することです(早ければ早いほどよい)。その課題の例では、ジョブは2つ目の`step1`でループするため、フローがそのステップに到達したときにだけ出力される警告では遅すぎます(また、実行されない分岐での重複は、後の実行やリスタートを壊す可能性があるにもかかわらず、決して報告されません)。

スコープ付きステップは唯一の例外です。その名前は作成せずに解決することができず、それが6.0.6で遅延バインディングを壊した原因です。そのため、フローが到達したときにチェックします。スコープ付きステップのないジョブでは、動作は [#3757](https://github.com/spring-projects/spring-batch/issues/3757) のとおりに維持される必要があります。

[#5682](https://github.com/spring-projects/spring-batch/issues/5682) を再レビューする際には、偶発的な複雑さを持ち込まないようにし、できるだけシンプルに保つよう努めます。





### コメント 8 by fmbenhassine (2026-12-02)

> [#5682](https://github.com/spring-projects/spring-batch/pull/5682) を再レビューする際には、偶発的な複雑さを持ち込まないようにし、できるだけシンプルに保つよう努めます。

更新後の [#5682](https://github.com/spring-projects/spring-batch/issues/5682) をレビューしましたが、シンプルにする方法がなかなか見つかりません。今にして思えば、警告を1つ出すにはコードが多すぎます(PRの問題ではなく、アプローチ自体の問題です)。したがって、機能を維持しつつ偶発的な複雑さを持ち込まないために、ここでトレードオフが必要だと考えています。[#3757](https://github.com/spring-projects/spring-batch/issues/3757) の目標は、ジョブの _起動時_ に重複するステップ名についてユーザーに警告することですが、スコープ付きステップがそれを妨げています。そのため、ジョブにスコープ付きステップがある場合はそのチェックをスキップするのが、良い折衷案だと思います(特に、ステップ名は一意でなければならないことをすでにドキュメントに記載しており、ステップではなくステップのコンポーネントにスコープを付けることを推奨しているためです)。スコープ付きステップのないジョブでは、機能はまったく同じです。スコープ付きステップのあるジョブでは、チェックがスキップされたことをユーザーに通知し、スコープ付きステップの名前が一意であることを確認するよう引き続き求めます。

私が変更を担当し、お二人を共同作成者として追加します。


### コメント 9 by TDesjardins (2026-12-24)

迅速な修正をありがとうございます!6.0.7(Spring Boot 4.1.4経由)で、私たちの環境で動作することを確認できました。6.0.6で失敗していたジョブが、回避策なしで再び完了するようになりました。

いずれにせよ回避策は維持し、値を`@JobScope`のステップにインジェクションする代わりに、実行時に`jobExecutionContext`から読み取ります。推奨されるアプローチを教えていただきありがとうございます。

この件に取り組んでくださった @thxwelchs さんと @quaff さんにも感謝します!
