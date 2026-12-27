*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました）*

# ステップの ExitStatus に一致する遷移がない場合、JobFlowExecutor が共有スレッド上でジョブ実行をまたいで StepExecution をリークする

**Issue番号**: #5514
**状態**: closed | **作成者**: MenschNestor | **作成日**: 2026-09-01
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5514

## 内容

*AI の支援を受けたレポートが歓迎されない場合はここで読むのをやめていただけるよう、最初に開示します。この分析は AI ツールの支援を受けています。以下のすべての主張は、引用した Spring Batch のソースに照らして確認しており、添付のサンプルは、そこで説明している動作を確認するためにビルドして実行しています。*

**バグの説明**

`JobFlowExecutor` は、現在のステップ実行を **static** フィールドに保持しています。

```java
// JobFlowExecutor.java:45
private static final ThreadLocal<StepExecution> stepExecutionHolder = new ThreadLocal<>();
```

このホルダーは `close()` によってのみクリアされます。`SimpleFlow.resume` では、`executor.close()` は両方の `catch` ブロックとループの後で呼び出されますが、`nextState(...)` は保護された `try` の*外側*にあります。

```java
// SimpleFlow.java, resume(...)
try {
    status = state.handle(executor);
    stepExecution = executor.getStepExecution();
}
catch (FlowExecutionException e) { executor.close(new FlowExecution(stateName, status)); throw e; }
catch (Exception e)              { executor.close(new FlowExecution(stateName, status)); throw new FlowExecutionException(...); }

state = nextState(stateName, status, stepExecution);   // throws here, no close()
```

`FlowJob.doExecute` は `finally` なしで例外をキャッチして再スローするため、ここでもホルダーをクリアするものはありません。

そのため、ステップがフローで網羅されていない `ExitStatus` で終了すると、`nextState` が `FlowExecutionException: Next state not found ...` をスローし、そのジョブの `StepExecution` は、ジョブ実行が終了した後もスレッドにバインドされたまま残ります。ホルダーは static であるため、そのスレッド上の以降のすべての `JobFlowExecutor` からこれが見えてしまいます。

そのスレッド上の次のジョブ実行は、自身のステップを実行する*前に*、`StepState.handle` から `abandonStepExecution()` を呼び出します。

```java
// JobFlowExecutor.java:100
public void abandonStepExecution() {
    StepExecution lastStepExecution = stepExecutionHolder.get();
    if (lastStepExecution != null && lastStepExecution.getStatus().isGreaterThan(BatchStatus.STOPPING)) {
        lastStepExecution.upgradeStatus(BatchStatus.ABANDONED);
        jobRepository.update(lastStepExecution);
    }
}
```

これは、現在のジョブ実行が所有していない `StepExecution` を読み書きします。添付のサンプルで再現できた結果は次の 3 つです。

1. **ジョブが自分自身を無効化する。** そのジョブの次の実行が、前回の実行が残した step execution を abandon します。`SimpleStepHandler.shouldStart` は `ABANDONED` に対して `false` を返すため、ステップは二度と実行されません。以降の起動ではすべて "Step already complete or not restartable, so no action to execute" とログに出力され、フローは `FAILED` を受け取り、実行は失敗します。1 つのジョブ、1 つのスレッドで発生し、並行性は不要です。
2. **無関係なジョブが破壊される。** 別のジョブがそのスレッド上で次に実行されると、*最初の*ジョブの step execution を abandon し、恒久的に無効化します。これは、2 番目のジョブ自身のフローが完全に正しく定義されている場合でも起こります。自分とは無関係なジョブの欠陥のために、不利益を被るのです。
3. **その行を所有したことのないジョブで `OptimisticLockingFailureException` が発生する。** `isGreaterThan(STOPPING)` は `ABANDONED` でも満たされるため、その行は繰り返し更新され続けます。スレッドプールでは、各スレッドが自分のコピーを保持し続けます。あるスレッドの更新によってバージョンが上がると、他のスレッドが保持するコピーは古くなります。

```
org.springframework.dao.OptimisticLockingFailureException: Attempt to update step execution id=442
  with wrong version (340), where current version is 341
    at org.springframework.batch.core.repository.dao.jdbc.JdbcStepExecutionDao.updateStepExecution(JdbcStepExecutionDao.java:252)
    at org.springframework.batch.core.repository.support.SimpleJobRepository.update(SimpleJobRepository.java:174)
    ...
    at org.springframework.batch.core.job.flow.JobFlowExecutor.abandonStepExecution(JobFlowExecutor.java:104)
    at org.springframework.batch.core.job.flow.support.state.StepState.handle(StepState.java:67)
    at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:166)
Wrapped by: org.springframework.batch.core.job.flow.FlowExecutionException: Ended flow=ocrJob at state=ocrJob.step0 with exception
```

このトレースに含まれる step execution id は、フローが失敗したと報告されているジョブとは*別の*ジョブのステップのものである点に注意してください。

私たちは本番環境でこの問題に遭遇しました。フロー定義が不完全だった 1 つのジョブが、サービスを再起動するまで一切処理されなくなり、無関係な 3 つのジョブのスケジュール実行も巻き添えで停止しました。私たちのフロー定義が不完全だったことは認めており、*そのジョブ*が失敗すること自体は、網羅されていない `ExitStatus` に対する文書化された動作です。想定していなかったのは、他のジョブのバッチメタデータが黙って破壊されることです。

**環境**

* 本番インシデントでは Spring Batch 6.0.3、添付のサンプルは 6.0.4 に対して実行。`JobFlowExecutor` と `SimpleFlow` の該当コードは、これらの間および 2026-09-01 時点の `main` で変更されていないため、引用した行番号は 3 つすべてに当てはまります。
* Spring Boot 4.0.6
* Java 21
* H2、インメモリ、JDBC の `JobRepository`
* ジョブは、9 スレッドの `ThreadPoolTaskScheduler` 上の Spring `@Scheduled` cron タスクから起動され、自動構成された `JobOperator` をデフォルトの `SyncTaskExecutor` で使用しているため、ジョブ実行は共有のスケジューラスレッド上で直接実行されます。

この問題が顕在化するのは、スレッドが共有されている条件のためです。プールされた executor からジョブを起動する構成であれば、どれでもこの問題に遭遇する可能性があります。

**再現手順**

添付のサンプルがこれらすべてを行います。要点は次のとおりです。

1. 1 つの終了ステータスのみを網羅するフローを持つジョブを設定します。例: `new JobBuilder("jobA", jobRepository).start(step).on("COMPLETED").stop().end().build()`。この形式は、`JobInstance` をスケジュールで再起動可能な状態に保つためのものです。
2. ステップを失敗させ、その `ExitStatus` を `FAILED` にします。
3. ジョブを実行します。`FlowExecutionException: Next state not found in flow=jobA for state=jobA.step0 with exit status=FAILED` で失敗します。
4. **同じスレッド上で**再度実行します。そのステップの step execution は `ABANDONED` とマークされ、ステップは実行されません。以降も二度と実行されません。
5. 手順 4 で別のジョブに置き換えると、そのジョブのフローがどのようなものであっても、`jobA` の step execution が同じ方法で破壊されます。
6. 小さなスレッドプールで繰り返すと、さらに上記の `OptimisticLockingFailureException` が発生します。

私たちの実際のジョブでは、再起動可能なジョブは完了済みのステップを再実行するためにこれが必要なので、ステップに `allowStartIfComplete(true)` も設定しています。ただし、これはここでは関係しません。失敗するパスは `shouldStart` の `COMPLETED` 分岐に到達しないためで、添付のサンプルはこの設定の有無にかかわらず同じように再現します。サンプルを最小限に保つため、サンプルでは省略しています。

**期待される動作**

ジョブ実行が、別のジョブ実行の `StepExecution` を読み書きすることは決してあってはなりません。具体的には次のとおりです。

* `stepExecutionHolder` は `static` であってはなりません。これは実行ごとの状態を保持しており、`JobFlowExecutor` は `FlowJob.doExecute` ですでにジョブ実行ごとに作成されているため、この状態を JVM 全体のものにしているのは修飾子だけのように見えます。
* ホルダーは、`nextState` がスローする場合も含め、フローが終了するたびにクリアされるべきです。たとえば、`nextState` を保護されたブロックの内側に移動するか、`finally` でクリアします。

どちらか一方の変更だけでも連鎖を断ち切れますが、両方とも個別に行う価値があるように思われます。

不完全なフロー定義は私たち側の設定エラーであり、それを持つジョブを失敗させるべきです。それによって、別のジョブの step execution が `ABANDONED` とマークされたり、無関係なジョブが楽観的ロックのエラーで失敗したりすることがあってはなりません。

**最小限の完全な再現例**

添付: `spring-batch-mcve.zip`（テンプレートから作成。`pom.xml` と 1 つのクラスのみで、`target` ディレクトリなし）。

```shell
unzip spring-batch-mcve.zip && cd spring-batch-mcve
mvn package exec:java -Dexec.mainClass=org.springframework.batch.MyBatchJobConfiguration
```

リークはスレッドにバインドされているため、4 つのシナリオをそれぞれ別のスレッドで実行します。

```
SCENARIO 1 - a job with an uncovered ExitStatus never runs its step again
  times the step actually ran : 1   (expected 2)
  step execution status       : ABANDONED

SCENARIO 2 - control: the same job, with a catch-all transition
  times the step actually ran : 2   (expected 2)
  step execution status       : FAILED

SCENARIO 3 - an unrelated job corrupts the first job's StepExecution
  leakingJob step status, before innocentJob runs : FAILED
  leakingJob step status, after  innocentJob runs : ABANDONED
  leakingJob step runs before / after relaunch    : 1 / 1

SCENARIO 4 - retained stale copies collide with OptimisticLockingFailureException
  worker-2 causes :
      JobExecutionException: Flow execution ended unexpectedly
      FlowExecutionException: Ended flow=jobC at state=jobC.step0 with exception
      OptimisticLockingFailureException: Attempt to update step execution id=1 with wrong version (4), where current version is 5

ALL SCENARIOS BEHAVED AS DESCRIBED
```

シナリオ 2 は対照実験です。同じジョブに `.from(step).on("*").fail()` を追加すると、両方の起動でステップが実行され、`FAILED` のままになります。したがって、回復するジョブと二度と実行されないジョブの唯一の違いは、遷移の欠如です。シナリオ 3 では、`innocentJob` は正しく定義されたフローと別の `JobRepository` エントリを持っていますが、2 つのジョブがスレッドを共有しているため、依然として `leakingJob` の step execution を abandon できてしまいます。

issue を起票する前にトラッカーを検索しました: `JobFlowExecutor`、`abandonStepExecution`、`stepExecutionHolder`、`FlowExecutor`、`ThreadLocal`、`Next state not found`、`ABANDONED`、および `related-to: optimistic-locking` ラベル。最も近い既存のレポートは [#1826](https://github.com/spring-projects/spring-batch/issues/1826) ですが、これは `AbstractStep.execute` におけるコミット失敗のパスであり、異なるメカニズムです。

[spring-batch-mcve.zip](https://github.com/user-attachments/files/31704251/spring-batch-mcve.zip)

## コメント

### コメント 1 by MenschNestor (2026-09-01)

説明文のものに代わる、更新したサンプルを添付します。4 つのシナリオと動作は同じです。変更点は 2 つで、どちらも出力を読みやすくするためのものです。

**シナリオ 4 が例外を出力するようになりました。** Spring Batch は `AbstractJob` から ERROR レベルでこれをログに出力しますが、`exec:java` は Maven の JVM 内で実行され、その SLF4J バインディングを共有するため、コンソールに出力されるかどうかは Maven の起動方法に依存します。最初のバージョンを実行した同僚は 1 行のサマリーしか見ず、シナリオが再現しなかったと判断しました。これは無理もないことです。そこで、サンプルがスタックトレースを自身で出力するようにしました。

```
org.springframework.dao.OptimisticLockingFailureException: Attempt to update step execution id=1 with wrong version (4), where current version is 5
	at org.springframework.batch.core.repository.dao.jdbc.JdbcStepExecutionDao.updateStepExecution(JdbcStepExecutionDao.java:256)
	at org.springframework.batch.core.repository.support.SimpleJobRepository.update(SimpleJobRepository.java:171)
	...
	at jdk.proxy3/jdk.proxy3.$Proxy27.update(Unknown Source)
	at org.springframework.batch.core.job.flow.JobFlowExecutor.abandonStepExecution(JobFlowExecutor.java:104)
	at org.springframework.batch.core.job.flow.support.state.StepState.handle(StepState.java:67)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.resume(SimpleFlow.java:166)
	at org.springframework.batch.core.job.flow.support.SimpleFlow.start(SimpleFlow.java:141)
	at org.springframework.batch.core.job.flow.FlowJob.doExecute(FlowJob.java:135)
```

これは説明文にある本番のトレースと同じ形です。`JdbcStepExecutionDao` に到達する更新は `abandonStepExecution` によるもので、現在のジョブ実行が自身のステップを実行する前に `StepState.handle` から呼び出されています。

**意図的なステップ失敗がスタックトレースを持たなくなりました。** Spring Batch はそれを StepExecution の `exitDescription` に保存し、以降の起動のたびにそれをログに出力するため、以前のバージョンでは、本題ではない例外の 25 行のトレースが繰り返され、自身の調査結果が埋もれていました。失敗はスタックレスの例外になり、フレームワーク自身の証拠が 1 行で読めるようになりました。

```
INFO o.s.b.core.job.SimpleStepHandler - Step already complete or not restartable, so no action to
execute: StepExecution: id=1, version=4, name=jobAStep, status=ABANDONED, exitStatus=FAILED, ...
```

それ以外は変更しておらず、観察される動作は同一です。

[spring-batch-mcve.zip](https://github.com/user-attachments/files/31704971/spring-batch-mcve.zip)

### コメント 2 by jjj-n (2026-09-08)

この課題に取り組みたいと思います。報告された動作を再現し、executor のクリーンアップとジョブ実行間の分離をカバーするリグレッションテストを含む修正を用意しました。まもなく PR を作成します。


### コメント 3 by fmbenhassine (2026-10-05)

これは有効な課題です。ご報告ありがとうございます。74975c506 でのリグレッションのようです。

次のリリースで修正する予定です。
