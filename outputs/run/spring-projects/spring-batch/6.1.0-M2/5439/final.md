*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:08:29に生成されました。*

# SimpleJobOperator.restart(JobExecution)が実際の失敗理由を「job execution already running」という誤解を招くメッセージで隠してしまう

## 課題概要

`SimpleJobOperator.restart(JobExecution)` でジョブの再起動に失敗すると、本当の理由が何であっても「job execution already running（ジョブ実行はすでに実行中）」というメッセージの `JobRestartException` がスローされる、というバグです（[#5439](https://github.com/spring-projects/spring-batch/issues/5439)）。

代表例は、前回の実行（またはそのステップ実行の1つ）が `UNKNOWN` ステータスで終わっているケースです。本来は次の理由が伝わるべきです。

> Cannot restart job from UNKNOWN status. The last execution ended with a failure that could not be rolled back, so it may be dangerous to proceed. Manual intervention is probably necessary.

（訳：UNKNOWNステータスのジョブは再起動できません。前回の実行はロールバックできない失敗で終わっており、続行は危険な可能性があります。おそらく手動介入が必要です。）

ところが、このメッセージはcauseの中に隠れてしまい、最上位には「job execution already running」と表示されます。

**用語の補足**

- **`UNKNOWN` ステータス**: 処理結果を確定できなかったことを表す `BatchStatus` の値です。issueでは、並行する停止処理の下でステップの最終メタデータの保存に失敗した場合が例に挙げられています。そのまま再起動すると危険な可能性があるため、フレームワークは再起動を拒否します。
- **`SimpleJobOperator` と `TaskExecutorJobLauncher`**: 前者はジョブの開始や再起動などの運用操作を受け付ける側、後者は再起動の可否を確認してジョブを起動する側です。

**修正前の流れ（前回の実行が `UNKNOWN` の場合）**

```plantuml
@startuml
actor 利用者
participant "SimpleJobOperator" as Operator
participant "TaskExecutorJobLauncher" as Launcher

利用者 -> Operator : restart(jobExecution)
Operator -> Launcher : run(job, parameters)
Launcher -> Launcher : createJobExecution(...)\n前回の実行がUNKNOWNと判定
Launcher --> Operator : JobRestartException\n"Cannot restart job from UNKNOWN status..."
note over Operator
catch (Exception e) で捕捉し、
固定文言の例外に置き換える
end note
Operator --> 利用者 : JobRestartException\n"job execution already running"\n(本来の理由はcauseの中)
@enduml
```

**業務への影響**

ログの最上位メッセージだけを見ると、存在しない「実行中のジョブ」を探すことになり、本当に必要な手動介入が遅れるおそれがあります。ここでいう手動介入とは、一般的には、ジョブリポジトリ上の前回の実行とステップ実行のステータスを確認し、業務データがどこまで反映されたかを調べたうえで、再起動してよいかを人が判断することです（issueに手順の記載はなく、一般的な補足です）。ジョブがすでに完了している場合（`JobInstanceAlreadyCompleteException`）や、パラメータが不正な場合（`InvalidJobParametersException`）も、同じ誤ったメッセージになります。

## 原因

`SimpleJobOperator.restart(JobExecution)` が、`run(...)` からの例外を `catch (Exception e)` ですべてまとめて捕捉し、固定文言の `JobRestartException` でラップしていたためです。

```java
try {
    return run(job, parameters);
}
catch (Exception e) {
    throw new JobRestartException(
        String.format(ILLEGAL_STATE_MSG, "job execution already running", jobName, parameters), e);
}
```

`TaskExecutorJobLauncher.createJobExecution(...)` は、再起動できない条件に応じた具体的な例外をスローしています。問題は、それを受け取る `SimpleJobOperator` 側の変換処理にあります。

## 対応方針

[PR [#5440](https://github.com/spring-projects/spring-batch/issues/5440)](https://github.com/spring-projects/spring-batch/pull/5440) の差分では、`SimpleJobOperator` の `restart(JobExecution)` にある `catch (Exception e)` を廃止し、例外の型ごとの処理に置き換えています。

```java
catch (JobExecutionAlreadyRunningException e) {
    throw new JobRestartException(
            String.format(ILLEGAL_STATE_MSG, "job execution already running", jobName, parameters), e);
}
catch (JobInstanceAlreadyCompleteException | InvalidJobParametersException e) {
    throw new JobRestartException(e.getMessage(), e);
}
```

**`run(...)` がスローする例外ごとの変化**

| 例外（失敗理由） | 修正前の最上位メッセージ | 修正後の最上位メッセージ | 修正後のcause |
|---|---|---|---|
| `JobExecutionAlreadyRunningException`（本当に実行中） | already running | already running（変更なし） | 元の例外 |
| `JobRestartException`（`UNKNOWN` など） | already running | 元のメッセージ | ラップされず、元の例外がそのまま届く |
| `JobInstanceAlreadyCompleteException`（完了済み） | already running | 元の例外のメッセージ | 元の例外 |
| `InvalidJobParametersException`（パラメータ不正） | already running | 元の例外のメッセージ | 元の例外 |

テストとしては、`testRestartFromUnknownStatusSurfacesRealReason` が追加されています。完了した実行を `UNKNOWN` に更新してから再起動し、`JobRestartException` のメッセージに「Cannot restart job from UNKNOWN status」が含まれることを確認する内容です。

**アップグレード時の確認点**

修正の対象マイルストーンは 6.1.0-M2 です。6.0.x系へのバックポート用ラベルも付いていますが、入力情報からは取り込み先のバージョンを確認できないため、6.0.x系の利用者はリリースノートを確認してください。

- **メッセージの文言に依存した処理**: ログ監視などで「job execution already running」を条件にしている場合、修正後に一致するのは本当に実行中のケースだけになります。
- **`getCause()` に依存した処理**: `UNKNOWN` のケースではラップが1段なくなります。このケースでは `getCause()` が `null` を返すため、`e.getCause().getMessage()` と書いていると `NullPointerException` になります。cause から本来の理由を取り出している場合は、最上位の例外のメッセージを見るように見直しが必要です。
- **その他の例外**: 差分からは、上記以外の実行時例外が `JobRestartException` にラップされず、そのまま呼び出し元に届くようになると推測されます。この点はissueでは言及されていません。`restart(...)` の呼び出し側で `JobRestartException` だけをcatchしている場合は、その他の実行時例外を処理できるか確認してください。

**issue本文と差分の比較**

修正方針はissueの提案と実質的に一致しています。追加されたテストは `UNKNOWN` のケースのメッセージだけを検証しており、causeの保持や、実行中・完了済み・パラメータ不正の各ケースは対象外です。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 入力情報に明記がなく、特定できません。`for: backport-to-6.0.x` ラベルが付いているため、6.0.x系も影響を受けると推測されます。
- **バグが発生したコミット**: 入力情報に記載がないため、リンクを示せません。
