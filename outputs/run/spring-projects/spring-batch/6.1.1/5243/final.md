*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:55:20に生成されました。*

# JobExecutionListener#afterJobの契約を明確化する(ステータスは保存済みであり、リスナーはジョブの結果を変更すべきではない)

## 課題概要

`JobExecutionListener#afterJob`が呼び出される時点で、ジョブのステータスはすでに`JobRepository`へ保存されています。ところが、このことも、`afterJob`でステータスを変更すべきでないことも、Javadocには書かれていませんでした。このissueは、それをJavadocに明記するものです。**今回の修正はJavadocの明確化のみで、コードの動作は変わりません。**

ただし、背景にはSpring Batch 6での保存タイミングの変更があります。v5以前から移行する場合、`afterJob`の使い方によっては影響を受けます。

### 報告された問題

報告者は、外部スケジューラー（Control-M）からREST API経由でジョブを起動し、実行中は`JobExplorer`経由で`JobRepository`へ定期的に問い合わせて、ジョブの終了を判定しています。Spring Batch 6以降、この構成で次の問題が生じました。

- `afterJob`でレポートを作成している最中でも、スケジューラーがジョブを終了済みと認識し、スケジューラー側の後続処理（レポートのアーカイブシステムへの転送）へ進む可能性がある
- レポート作成に失敗したらジョブ全体を`FAILED`にして後続を止めたいが、その前に終了と判定され得る
- `afterJob`の実行まで含めて終了したかどうかを、外部から`JobRepository`経由で判定できない

### v5とv6の保存順序の違い

v5では`afterJob`の実行中、`JobRepository`上のステータスは`STARTED`のままでしたが、v6では最終ステータスが見えます。

```plantuml
@startuml
participant "AbstractJob" as Job
participant "JobRepository" as Repo
participant "JobExecutionListener" as Listener
participant "外部スケジューラー" as Scheduler

== v5 ==
Job -> Job : 最終ステータスと終了時刻を設定（メモリ上）
Job -> Listener : afterJob(jobExecution)
activate Listener
Scheduler -> Repo : ステータスを問い合わせ
Repo --> Scheduler : STARTED（終了時刻なし）
Listener --> Job
deactivate Listener
Job -> Repo : 実行を保存（1回のみ）

== v6 ==
Job -> Job : 最終ステータスを設定（メモリ上）
Job -> Repo : 最終ステータスを保存
Job -> Listener : afterJob(jobExecution)
activate Listener
Scheduler -> Repo : ステータスを問い合わせ
Repo --> Scheduler : 最終ステータス（COMPLETEDなど）
note right of Scheduler : afterJobの実行中でも\n終了と判定し得る
Listener --> Job
deactivate Listener
Job -> Repo : 2回目の更新（カスタムExitStatusなど）
@enduml
```

## 原因

**直接の要因は、保存順序の変更です。** [コミット 36068b5](https://github.com/spring-projects/spring-batch/commit/36068b5db84ff242032e9b00515454a84e0745d2)により、ジョブのステータスは`afterJob`の呼び出し前に保存されるようになりました。

メンテナーによると、これはバグではなく意図された変更です。`afterJob`はジョブの一部ではなく、成功・失敗を問わずジョブの終了後に呼び出される拡張ポイントです。v5では、同じ実行の状態が、リスナーから読むか`JobRepository`から読むかで異なっていました。ステップに関する[#4362](https://github.com/spring-projects/spring-batch/issues/4362)と同じ問題で、このコミットはその修正のために導入されました。

**ドキュメント面の原因は、`afterJob`の前提（ステータスは保存済みで、変更すべきでないこと）がJavadocに明記されていなかったことです。** そのため、報告者は「`afterJob`でステータスを変更できる」と認識していましたが、メンテナーの見解は「変更することは想定していない」であり、両者に食い違いがありました。

## 対応方針

### 実際の変更内容（diff）

[PR [#5612](https://github.com/spring-projects/spring-batch/issues/5612)](https://github.com/spring-projects/spring-batch/pull/5612)で、`JobExecutionListener.java`の`afterJob`のJavadocに次の趣旨が追記されました。

> ジョブのステータスはすでにジョブリポジトリに保存されており、このコールバックで変更すべきではない。

ほかの変更は著作権年の更新のみです。実行コードやテストの変更は含まれません。

### `afterJob`の使い方（メンテナーの見解）

issueのコメントでは、次の使い分けが示されています。なお、`BatchStatus`は`COMPLETED`や`FAILED`などフレームワークが管理する実行ステータスです。一方、`ExitStatus`は終了ステータスで、`COMPLETED WITH SKIPS`のようなカスタム値も設定できます。

| `afterJob`で行うこと | 可否 | 補足 |
|---|---|---|
| ステータスを参照して処理を分岐する | 可 | `if (jobExecution.getStatus() == BatchStatus.X)`で判定する |
| カスタムの`ExitStatus`を設定する | 可 | `afterJob`の後の2回目の更新で保存される |
| ジョブの結果（`COMPLETED`／`FAILED`）を変える | すべきでない | 結果を左右する処理はステップとして実装する。今回の修正はJavadocのみで、変更を防ぐチェックが追加されたわけではない |

報告者のレポート作成のように、失敗したらジョブも失敗とすべき処理は、`afterJob`ではなくステップにすることが推奨されています。メンテナーは、ステップにすれば、レポート作成の途中なのに外部からは終了済みに見える、という状態を避けられると説明しています。

なお、ステータスの保存前に呼ばれる`beforeShutdown`メソッドを追加する案もコメントで出ていますが、今回のdiffには含まれません。

### issueの内容とdiffの齟齬

メンテナーがJavadocで明確にするとした内容のうち、一部はdiffに見当たりません。

| 項目 | issueコメント | diff |
|---|---|---|
| ステータスは保存済みで、変更すべきではない | 明記する方針 | 反映あり |
| カスタムの`ExitStatus`は例外として変更できる | 明記する方針 | 記載なし |
| 最終ステータスを左右する処理はステップに含める | 明記する方針 | 記載なし |

### v6を利用中、またはv6へ移行する場合の確認点

今回の修正はJavadocのみなので、取り込んでも動作は変わりません。確認が必要なのは、v6で入った保存タイミングの変更による影響です。

- **ポーリングで終了を判定しているか**: `JobRepository`上のステータスが最終状態でも、`afterJob`は実行中の可能性があります。
- **外部から`ExitStatus`を参照しているか**: `BatchStatus`が最終状態になっていても、`afterJob`で設定したカスタムの`ExitStatus`は、`afterJob`の後の2回目の更新まで`JobRepository`に反映されません。
- **`afterJob`の成果物を後続処理が使うか**: レポートやログファイルなどの完成前に、後続処理が始まるおそれがあります。該当する処理はステップへの移行を検討してください。
- **`afterJob`でジョブを`FAILED`に変更しているか**: 想定されていない使い方です。変更前のステータスで終了と判定され得るため、失敗し得る処理をステップへ移してください。
