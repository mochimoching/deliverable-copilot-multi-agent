*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:44:56に生成されました。*

# 実行中のジョブを開始しようとした際の例外メッセージが不正確

## 課題概要

実行中のジョブを同じパラメータでもう一度開始しようとすると、`JobExecutionAlreadyRunningException` がスローされます。二重起動を防ぐこの動作自体は正常です。[#5280](https://github.com/spring-projects/spring-batch/issues/5280) で問題とされているのは、**例外メッセージに、いま動いている `JobExecution` ではなく `JobInstance` の情報が表示される**点です。そのため、どの実行が動いているのかをメッセージから判断できません。

**`JobInstance` と `JobExecution` の違い**: `JobInstance` は、ジョブ名と識別パラメータで決まる論理的な実行単位です。`JobExecution` は1回ごとの実行の記録で、実行ID、開始時刻、ステータスなどを持ちます。

### 再現の流れ

issue の再現コードでは、`TaskExecutor` に `SimpleAsyncTaskExecutor` を使い、ジョブを非同期で起動しています。1回目の `start` はジョブの完了を待たずに戻るため、ステップが5秒間スリープしている間に2回目の `start` が呼ばれ、例外になります。

## 原因

`TaskExecutorJobLauncher` の `createJobExecution` メソッドは、既存の `JobExecution` を順に調べ、`execution.isRunning()` が `true` であれば例外をスローします。実行中の `JobExecution` が手元にあるにもかかわらず、メッセージには `jobInstance` を連結していました（[該当コード](https://github.com/spring-projects/spring-batch/blob/b024116968ac5dd89ea84a8a3048d0e4a39d7519/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/TaskExecutorJobLauncher.java#L135-L138)）。

## 対応方針

[PR [#5424](https://github.com/spring-projects/spring-batch/issues/5424)](https://github.com/spring-projects/spring-batch/pull/5424) で、`TaskExecutorJobLauncher` の例外メッセージに連結する変数を `jobInstance` から `execution` に変更しました。変更はこの1行だけです。

```diff
 throw new JobExecutionAlreadyRunningException(
-		"A job execution for this job is already running: " + jobInstance);
+		"A job execution for this job is already running: " + execution);
```

修正前のメッセージ例（issue の出力例にある `JobInstance` の表記から組み立てた例）:

```text
A job execution for this job is already running: JobInstance: id=1, version=null, Job=[job]
```

修正後のメッセージ例（issue の出力例より。`...` は省略）:

```text
A job execution for this job is already running: JobExecution: id=1, version=null, startTime=2026-02-12T08:17:24.115279, ... status=STARTED, ...
```

修正後は、実行中のジョブの実行ID、開始時刻、ステータスが分かるようになります。

### 業務への影響

- **障害調査**: 二重起動で失敗したとき、どのジョブ実行が動いているのかを例外メッセージから特定しやすくなります。メッセージの実行IDを使えば、`BATCH_JOB_EXECUTION` テーブルで該当する実行をすぐに検索でき、開始時刻からいつ起動したジョブが残っているのかも確認できます。issue の出力例では `JobExecution` の文字列表現に `JobInstance` の情報も含まれているため、ジョブインスタンスの情報も引き続き読み取れます。
- **アップグレード時の確認**: 例外の型と発生条件は変わらないため、例外を捕捉する処理への影響はないと考えられます。ログ監視などでメッセージの `JobInstance` 部分を解析している場合は、書式が変わるため確認してください。
- **対象バージョン**: マイルストーンは 6.1.0-M2 です。6.0.x へのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いていますが、反映されたかどうかは issue と PR [#5424](https://github.com/spring-projects/spring-batch/issues/5424) の差分からは確認できません。6.0.x を使っている場合は、利用中のバージョンのリリースノートで [#5280](https://github.com/spring-projects/spring-batch/issues/5280) の有無を確認してください。

### 補足：issue の出力例について

issue の出力例には、修正後と同じ形式のメッセージ（`JobExecution: id=1, ... status=STARTED ...`）が載っています。修正前の表示例として読まないよう注意してください。課題の説明と出力例が一致しない理由は issue に書かれていません。
