*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:52:30に生成されました。*

# リモートパーティショニングでシャットダウン中にマルチスレッドのワーカーステップがハングする

## 課題概要

リモートパーティショニングのワーカー側で、チャンクを並列処理しているステップがシャットダウン時に正しく停止しない、という課題です（[#4431](https://github.com/spring-projects/spring-batch/issues/4431)、マイルストーン 6.1.0）。

問題は2段階に分かれます。

1. **報告時（Spring Batch 5.0.2）**：ワーカーが無限ループに入り、アプリケーションが終了しない
2. **Spring Batch 6 の新しいチャンク実装**：無限ループは再発しないが、ステップが `STOPPED` ではなく `FAILED` で保存される

今回の修正コミットが直接直しているのは2です。`ChunkOrientedStep` に割り込み専用の処理を追加し、停止時に `STOPPED` で終了するようにしました。

### 発生する構成と条件

- JMS 経由で、パーティションの処理をワーカーに依頼している
- ワーカー側のステップに `ThreadPoolTaskExecutor` を設定し、チャンクを並列に処理している
- シャットダウンを始めてから、グレースフル期間（実行中の処理の終了を待つ猶予時間）内にステップが終わらない

**用語の補足**

- **リモートパーティショニング**：マネージャーが処理対象のデータを分割し、別プロセスのワーカーが各パーティションをステップとして実行する方式です。
- **グレースフルシャットダウン**：実行中の処理が終わるのを一定期間（グレースフル期間）待ってから終了する方式です。本件では、期間を過ぎると実行中のスレッドに割り込みがかかります。
- **割り込み**：Java でスレッドに中断を依頼する仕組みです。キュー待ちなどでブロック中のスレッドでは `InterruptedException` が発生します。

### 期待動作と実際の動作

| 状況 | アプリケーションの終了 | ステップの状態 |
|---|---|---|
| 期待される動作 | グレースフル期間後に `ApplicationContext` が閉じ、NPE などの例外も出ない | `STOPPED` |
| 報告時（5.0.2） | 無限ループでハングする | `STOPPED` にならない |
| Spring Batch 6・修正前 | 元の無限ループは再発しない | `FAILED` |
| 修正後 | 元の無限ループは再発しない | `STOPPED` |

`STOPPED` は「途中で止めた」、`FAILED` は「エラーで失敗した」ことを表します。計画的な停止が `FAILED` と記録されると、運用上、本当の障害と見分けにくくなります。例えば、計画停止のたびに障害アラートが上がる、`FAILED` を条件にした自動リカバリーが動く、といった誤検知につながります。

issue のコメントでも、EC2 のシャットダウン時に実行中のジョブを安全に止め、新しいマシンで続きから処理したいという要望が寄せられています。

## 原因

### 1. 無限ループ（5.0.2 で報告された問題）

旧来の実装では、繰り返し処理を担う `RepeatTemplate` が割り込みを受けてもループを抜けられませんでした。

1. `RepeatTemplate.executeInternal()` が `TaskExecutorRepeatTemplate.getNextResult()` を呼び、処理結果をキューで待つ
2. シャットダウンの割り込みにより、キュー待ちが `InterruptedException` で失敗し、`RepeatException` に変換される
3. [ループを続けるかどうかを示す `running`](https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L215-L217) が `false` にならない。`RepeatContext`（繰り返しの進行状況や終了指示を保持するオブジェクト）にも終了の印が付かない。そのため、ループが続く

割り込み後の例外処理では、取り出した原因が `null` になり、NPE が起こり得ることも報告されています。該当箇所は、[`DefaultExceptionHandler`](https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/exception/DefaultExceptionHandler.java#L37-L39)、[`RepeatTemplate`](https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L288-L290)（DEBUG ログの有効時のみ）、[`AbstractStep`](https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L232)（ループを強制的に抜けさせた場合）です。

### 2. `FAILED` で保存される（Spring Batch 6 で残った問題）

`ChunkOrientedStep` の並行処理用メソッド `processChunkConcurrently` に、`InterruptedException` 専用の処理がありませんでした。diff から読み取れる範囲では、割り込みが汎用の `catch (Exception e)` に入り、通常のエラーと同じ扱いになっていたと推測されます。

## 対応方針

### 無限ループ：新しいチャンク実装への移行

コメントでは、`TaskExecutorRepeatTemplate` に依存しない新しいチャンク指向処理モデル（[#3950](https://github.com/spring-projects/spring-batch/issues/3950)）で改善される見込みが示されていました。その後、JMS ワーカーのサンプルを Spring Batch 6 に更新して確認した結果、元の無限ループは再発しませんでした。新実装は `ChunkOrientedStep`、旧実装は `TaskExecutorRepeatTemplate` を使う側です。追加テストでは `new StepBuilder(...).chunk(5).transactionManager(...)` の形で新実装のステップを組み立てているので、自分のステップ定義がどちらの実装を使うかを確認してください。

### `FAILED` で保存される問題：割り込み専用の処理を追加

コミット [cacd319e](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9) で、`ChunkOrientedStep` の `processChunkConcurrently` に `InterruptedException` 専用の catch が追加されました。割り込みを受けると、主に次の処理を行います。

- 現在のチャンクをロールバックする
- 未完了の処理タスクをキャンセルする
- ステップに停止を指示し、`STOPPED` で終わらせる

あわせて、スレッドの割り込み状態も復元します。`InterruptedException` の発生時に割り込み状態がクリアされるためです。復元しておくと、呼び出し元も割り込みがあったことを検知できます。

```plantuml
@startuml
participant "シャットダウン処理" as S
participant "ChunkOrientedStep\n(ワーカー)" as W
participant "処理タスク\n(ThreadPoolTaskExecutor)" as T
participant "トランザクション" as TX
database "JobRepository" as R

W -> T : アイテムの処理を並列に依頼
W -> W : 処理結果を待つ
S -> W : 割り込み
W -> W : InterruptedException を捕捉
W -> TX : setRollbackOnly()
W -> W : ロールバック件数を加算\nsetTerminateOnly()
W -> T : cancel(true)
W -> W : 割り込み状態を復元\nログを出力
TX -> TX : 現在のチャンクをロールバック
W -> R : STOPPED で保存
@enduml
```

### テストで確認されている挙動

追加された `ChunkOrientedStepShutdownTests` では、次の3点を確認しています。

| ケース | 結果 |
|---|---|
| 並列処理中のワーカーステップに割り込む | `STOPPED` で保存され、実行中の処理タスクはキャンセルされる。処理中のチャンクは書き込まれない |
| ワーカーステップを含むフローに割り込む | ワーカーステップとフローのステップがどちらも `STOPPED` になり、後続ステップは実行されない |
| `ItemProcessor` が例外をスローする | 従来どおり `FAILED` になる |

2つ目のケースでは再起動も検証しています。10件中5件をコミットした後に停止すると、再起動時は残りの5件だけが処理され、後続ステップも実行されて `COMPLETED` になります。

### 業務への影響

対象者ごとの対応は次のとおりです。

- **5.x で `TaskExecutor` による並列チャンクを使っている場合**：無限ループが起こる可能性があります。今回のコミットは旧実装を直していないため、Spring Batch 6 の新しいチャンク実装への移行を検討してください。
- **6.x の新しいチャンク実装で `taskExecutor` を設定している場合**：この修正を含む版（マイルストーンは 6.1.0）で、割り込みによる停止が `STOPPED` になります。
- **6.0.x を使っている場合**：修正が反映済みかどうかは入力情報から確認できないため、リリースノートで確認してください。

運用や実装では、次の点に注意してください。

- 今回の修正が効くのは、ステップの実行スレッドに割り込みが届いた場合です。自分のワーカーのシャットダウン設定で `STOPPED` になるかを、停止テストで確認してください。
- `taskExecutor` を設定したチャンクステップでは、割り込みによる停止が `STOPPED`、処理エラーが `FAILED` と区別して記録されます。`FAILED` を条件に監視や再実行をしている場合は、判定条件を見直すとよいでしょう。
- 処理中だったチャンクはロールバックされ、再起動時に処理し直されます。`ItemProcessor` 内で外部 API を呼ぶなど、トランザクション外の副作用がある場合は、二重実行への備えが必要です。
- 一般的な Java の性質として、割り込みに応答しない処理は `cancel(true)` ではすぐに止まりません。時間のかかる `ItemProcessor` は、割り込みに応答できる作りになっているか確認してください。

### issue 本文と diff の齟齬・補足

次の点には注意が必要です。

- **ハングの直接修正ではない**：issue のタイトルは「ハング」ですが、diff に `RepeatTemplate` や `TaskExecutorRepeatTemplate` の変更はありません。旧実装を使い続ける場合に無限ループが解消するかは、入力情報からは確認できません。
- **ワーカー側のシャットダウンフックは含まれない**：途中のコメントでは、ステップ実行用のシャットダウンフック（JVM の終了時に呼び出される後処理）と、その登録方法が必要とされ、[実験中のコミット](https://github.com/spring-projects/spring-batch/commit/8c51363c1636098167da92d95c42e0335997d946)も示されていました。今回の diff にはどちらも含まれていません。なお、マネージャー側のグレースフルシャットダウンは [#4965](https://github.com/spring-projects/spring-batch/issues/4965)、[#4023](https://github.com/spring-projects/spring-batch/issues/4023)、[#5028](https://github.com/spring-projects/spring-batch/issues/5028) で対応済みと説明されています。
- **バックポートの状況は不明**：`for: backport-to-6.0.x` ラベルは付いていますが、6.0.x に反映済みかどうかは入力情報からは確認できません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**
  - 無限ループ：5.0.2（報告環境。Java 17.0.7、Spring Boot 3.1.1、PostgreSQL 15.3）
  - `FAILED` で保存される問題：Spring Batch 6（詳細なバージョンは記載なし）
- **バグが発生したコミット**：入力情報からは特定できません。
- **参考：修正コミット**（バグの混入コミットではありません）：[cacd319e](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9)
