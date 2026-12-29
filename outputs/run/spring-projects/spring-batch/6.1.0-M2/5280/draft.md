## 課題概要

実行中のジョブを同じパラメータでもう一度開始しようとすると、`JobExecutionAlreadyRunningException` がスローされます。二重起動を防ぐこの動作自体は正常です。[#5280](https://github.com/spring-projects/spring-batch/issues/5280) で問題とされているのは、**例外メッセージに、実行中のジョブ実行（`JobExecution`）ではなくジョブインスタンス（`JobInstance`）の詳細が表示される**点です。

**`JobInstance` と `JobExecution` の違い**: `JobInstance` は、ジョブ名と識別パラメータで決まる論理的な実行単位です。`JobExecution` は1回ごとの実行の記録で、実行ID、開始時刻、ステータスなどを持ちます。

### 再現の流れ

issue の再現コードでは、`TaskExecutor` に `SimpleAsyncTaskExecutor` を使い、ジョブを非同期で起動しています。1回目の `start` はジョブの完了を待たずに戻るため、ステップが5秒間スリープしている間に2回目の `start` が呼ばれ、例外になります。

```plantuml
@startuml
participant "利用者コード" as User
participant "JobOperator" as Operator
participant "TaskExecutorJobLauncher" as Launcher
participant "JobRepository" as Repository
participant "ワーカースレッド" as Worker

User -> Operator : start(job, parameters)（1回目）
Operator -> Launcher : run(job, parameters)
Launcher -> Repository : JobExecution を作成
Launcher -> Worker : ジョブを非同期で実行
activate Worker
Launcher --> Operator : JobExecution
Operator --> User : 完了を待たずに戻る

User -> Operator : start(job, parameters)（2回目）
Operator -> Launcher : run(job, parameters)
Launcher -> Launcher : createJobExecution(...)
Launcher -> Repository : 既存の JobExecution を取得
Repository --> Launcher : 実行中の JobExecution
Launcher -> Launcher : execution.isRunning() が true
Launcher --> Operator : JobExecutionAlreadyRunningException
Operator --> User : JobExecutionAlreadyRunningException
note over User, Launcher : この例外のメッセージが今回の修正対象

Worker -> Worker : ステップ完了
deactivate Worker
@enduml
```

## 原因

`TaskExecutorJobLauncher` の `createJobExecution` メソッドは、既存の `JobExecution` を順に調べ、`execution.isRunning()` が `true` であれば例外をスローします。実行中の `JobExecution` が手元にあるにもかかわらず、メッセージには `jobInstance` を連結していました（[該当コード](https://github.com/spring-projects/spring-batch/blob/b024116968ac5dd89ea84a8a3048d0e4a39d7519/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/TaskExecutorJobLauncher.java#L135-L138)）。

## 対応方針

[PR #5424](https://github.com/spring-projects/spring-batch/pull/5424) で、`TaskExecutorJobLauncher` の例外メッセージに連結する変数を `jobInstance` から `execution` に変更しました。変更はこの1行だけです。

```diff
 throw new JobExecutionAlreadyRunningException(
-		"A job execution for this job is already running: " + jobInstance);
+		"A job execution for this job is already running: " + execution);
```

| 項目 | 修正前 | 修正後 |
|---|---|---|
| 連結する変数 | `jobInstance` | `execution` |
| メッセージから分かる情報 | ジョブインスタンスの詳細 | 実行ID、開始時刻、ステータスなど、実行中のジョブ実行の詳細 |
| 例外の型 | `JobExecutionAlreadyRunningException` | 変更なし |
| 例外の発生条件 | `execution.isRunning()` が `true` | 変更なし |

### 業務への影響

- **障害調査**: 二重起動で失敗したとき、どのジョブ実行が動いているのかを例外メッセージから特定しやすくなります。issue の出力例では `JobExecution` の文字列表現に `JobInstance` の情報も含まれているため、ジョブインスタンスの情報も引き続き読み取れます。
- **アップグレード時の確認**: 例外の型と発生条件は変わらないため、例外を捕捉する処理への影響はないと考えられます。ログ監視などでメッセージの `JobInstance` 部分を解析している場合は、書式が変わるため確認してください。
- **対象バージョン**: マイルストーンは 6.1.0-M2 です。6.0.x へのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いていますが、反映されたかどうかは入力情報からは確認できません。

### issue 本文と diff の齟齬

修正方針は、issue 本文と diff で一致しています。ただし、issue に掲載された出力例は課題の説明と一致しません。本文ではジョブインスタンスの詳細が表示されると説明していますが、出力例のメッセージには `JobExecution: id=1, ... status=STARTED ...` とジョブ実行の詳細が出ており、修正後のコードに相当する内容です。この不一致の理由は、入力情報には記載されていません。
