*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:21:58に生成されました。*

# JobOperator.stopが実行中のステップのステップスコープのリーダーをクローズするため、再起動時にコミット済みのアイテムが再度読み込まれる

## 課題概要

チャンクステップの実行中に別スレッドから `JobOperator.stop` を呼び出すと、ステップがまだ使っている `@StepScope` のリーダーがクローズされ、読み込み件数が0に戻ってしまうバグです。ジョブは `STOPPED` で終わるため正常に停止したように見えますが、再起動すると先頭のアイテムから処理をやり直し、コミット済みのアイテムが二重に書き込まれます。

- Issue: [#5640](https://github.com/spring-projects/spring-batch/issues/5640)
- ラベル: `type: bug`、`in: core`、`for: backport-to-6.0.x`
- マイルストーン: 6.1.1

### 前提知識の補足

- **`@StepScope` と破棄コールバック**: `@StepScope` のBeanはステップの実行ごとに生成され、ステップの終了時に破棄されます。破棄時には登録済みのコールバックが実行され、リーダーのクローズもここで行われます。
- **`read.count` による再開位置の管理**: `AbstractItemCountingItemStreamItemReader` を継承したリーダーは、読み込み件数を `ExecutionContext` に `<リーダー名>.read.count` というキーで保存します。再起動時は、この値をもとに続きから読み込みます。
- **`StepSynchronizationManager`**: 実行中の `StepExecution` とそのコンテキスト（`StepContext`）をスレッドに結び付けるクラスです。ステップスコープのBeanは、このコンテキストを通じて管理されます。主なメソッドの違いは次のとおりです。
  - `register()`: 現在のスレッドに登録する
  - `close()`: その登録だけを外す
  - `release()`: 登録を外したうえで、ステップスコープのBeanも破棄する

### 期待される動作と実際の動作

issue の再現例は、1,000アイテムを `chunk(10)` で処理し、100アイテムを書き込んだ時点で `stop` を呼び出してから再起動するものです。

| 項目 | 期待 | 実際 |
|---|---|---|
| 初回実行のジョブの状態 | `STOPPED` | `STOPPED` |
| リーダーのクローズ | ステップのスレッドが終了時に1回だけ行う | `stop` を呼び出したスレッドも行う |
| 保存された `reader.read.count` | 100 | 0 |
| 再起動時の最初のアイテム | 101 | 1 |
| 再起動時の書き込み件数 | 900（101〜1000） | 1000 |
| 重複して書き込まれた件数 | 0 | 100 |

### 再現性

結果は `stop` が届くタイミングに左右されます。

| 条件 | 結果 |
|---|---|
| ラッチで `stop` をチャンクの処理中に固定（6.0.6 と `main`） | どちらも5回中5回再現 |
| ラッチなし（`main`） | 5回中2回は `read.count=0` を保存、1回は `FAILED` で終了、2回は影響なし |

影響がなかった2回は、`release()` の実行前にステップが終了していたケースです。報告者は、時間のかかるチャンクでは処理中に `stop` が届くのが通常だと述べています。

### 業務への影響

次の両方に当てはまるバッチは、影響を受ける可能性があります。

- `@StepScope` を付けた、`AbstractItemCountingItemStreamItemReader` 系のリーダー（件数で再開位置を管理するリーダー。`FlatFileItemReader`、`JdbcCursorItemReader`、`JdbcPagingItemReader` など）を使っている
- 実行中のジョブを `stop` で停止し、その後に再起動する運用がある

推奨クラスの `TaskExecutorJobOperator` も `SimpleJobOperator` の `stop` の処理を使うため、同じく影響を受けます。

リファレンスドキュメントの「Stopping a Job」に記載された停止方法に加え、同じ `stop` を呼び出す `JobExecutionShutdownHook`（JVMの終了時に実行中のジョブを停止するためのシャットダウンフック）も対象です。このフックを登録している場合は、自分で `stop` を呼び出していなくても該当する可能性があります。

ジョブの状態だけでは異常に気付けないため、該当する場合は次の点を確認してください。JDBC の `JobRepository` なら `BATCH_STEP_EXECUTION_CONTEXT` テーブルで、停止したステップの `<リーダー名>.read.count` を確認し、コミット済みのアイテムがあるのに0なら、このバグの疑いがあります。すでに再起動している場合は、書き込み先のデータに重複がないかを確認します。

修正のマイルストーンは 6.1.1 なので、該当する場合は修正を含むバージョンへの更新を検討してください。更新するまでは、`stop` で停止したジョブを再起動する前に、保存された `read.count` がコミット済みの件数と合っているかを確認してください。

## 原因

`SimpleJobOperator` の `stop` が、停止要求を出した後の後始末に `StepSynchronizationManager.release()` を使っていたことが原因です。`release()` は終了する実行のためのメソッドで、ステップスコープのBeanの破棄まで行います。しかし `stop` の時点では、ステップは別スレッドでまだ動いています。

問題は次の順に発生します（コードは `main` の cacd319ec 時点）。

1. **`stop` が `release()` を呼び出す**: `stop` は実行中の各ステップに対し、`register(stepExecution)`、`stop(...)`、`release()` を順に実行します。`StoppableStep` の分岐（[SimpleJobOperator.java#L378-L382](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L378-L382)）も、`StoppableTasklet` の分岐（[L370-L374](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/launch/support/SimpleJobOperator.java#L370-L374)）も同じ流れです。
2. **実行中のステップとコンテキストを共有する**: `stop` 側で登録したコンテキストは、実行中のステップが使っているものと同じです。コンテキストは全スレッド共通のマップで管理されます（[SynchronizationManagerSupport.java#L60](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L60)、[L83-L90](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L83-L90)）。マップのキーの `StepExecution` は、リポジトリから読み込んだ別インスタンスでも、idが同じなら同一とみなされます（[Entity.java#L94](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/Entity.java#L94)）。
3. **リーダーがクローズされる**: `release()`（[SynchronizationManagerSupport.java#L143-L158](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/SynchronizationManagerSupport.java#L143-L158)）が破棄コールバックを実行し（[StepContext.java#L165](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/scope/context/StepContext.java#L165)）、使用中のリーダーをクローズします。
4. **件数0が保存される**: `AbstractItemCountingItemStreamItemReader.close()` が `currentItemCount = 0` を設定し（[L136-L138](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/AbstractItemCountingItemStreamItemReader.java#L136-L138)）、ステップのスレッドが次の更新でその値を保存します。

```plantuml
@startuml
title 修正前：実行中のステップに stop を呼び出した場合

participant "ステップのスレッド" as StepThread
participant "停止を呼び出すスレッド" as Caller
participant "SimpleJobOperator" as Operator
participant "StepContext\n（共有）" as Context
participant "リーダー\n（@StepScope）" as Reader
database "JobRepository" as Repo

StepThread -> Reader : read()
note over StepThread
100アイテムを書き込み済み
（最後のチャンクは未コミット）
end note

Caller -> Operator : stop(jobExecution)
activate Operator
Operator -> Context : register(stepExecution)
note right of Context : idが同じため、実行中の\nステップのコンテキストを共有
Operator -> Operator : ステップへ停止を要求
Operator -> Context : release()
Context -> Reader : 破棄コールバック → close()
note right of Reader #FFCCCC : currentItemCount = 0
Operator --> Caller
deactivate Operator

StepThread -> Repo : read.count=0 を保存してコミット
StepThread -> StepThread : STOPPED で終了
note over StepThread, Repo : 再起動すると先頭のアイテムから処理される
@enduml
```

## 対応方針

修正内容は [PR [#5642](https://github.com/spring-projects/spring-batch/issues/5642)](https://github.com/spring-projects/spring-batch/pull/5642) の diff に基づきます。

### `SimpleJobOperator` の変更

`SimpleJobOperator` の `stop` にある `StoppableTasklet` と `StoppableStep` の両分岐に、同じ変更が2点入っています。

1. **`release()` を `close()` に置き換え**: 呼び出し元スレッドの登録だけを終了し、ステップスコープのBeanは破棄しないようにします。破棄は、ステップの終了時にステップ自身のスレッドが行います。
2. **`try/finally` の追加**: 停止処理やリポジトリの更新で例外が発生しても、必ず登録を解除します。修正前は、例外が発生すると後始末が実行されず、登録が残っていました。

```java
// 修正後（StoppableStep の分岐）
StepSynchronizationManager.register(stepExecution);
try {
    stoppableStep.stop(stepExecution);
    jobRepository.update(stepExecution);
    jobRepository.updateExecutionContext(stepExecution);
}
finally {
    StepSynchronizationManager.close();
}
```

この修正により、保存される `read.count` はコミット済みの件数と一致し、再起動時に続きから処理されることが期待されます。

### 追加されたテスト

`TaskExecutorJobOperatorTests` に次の2件が追加されています。

- `testStopDoesNotCloseTheScopeOfTheRunningStep`: `stop` を呼び出しても、実行中のステップの破棄コールバックが実行されないこと
- `testStopUnregistersTheStepExecutionWhenStoppingTheStepFails`: 停止処理が例外をスローしても、呼び出し元スレッドにコンテキストが残らないこと

### issue 本文と diff の比較

`release()` を `close()` に変更する中心の修正は issue の提案どおりで、両者に矛盾はありません。補足として、次の点が異なります。

- `try/finally` による例外時の後始末は issue の提案になく、diff で加わったものです。
- 追加テストが確認するのは破棄の有無と登録の解除です。issue の再現例のように、停止から再起動までを通して件数を確認するものではありません。

### 関連情報

- [#5308](https://github.com/spring-projects/spring-batch/issues/5308) に対しては、報告時点で2件のPR（[#5442](https://github.com/spring-projects/spring-batch/issues/5442)、[#5448](https://github.com/spring-projects/spring-batch/issues/5448)）がオープンでした。報告者によると、どちらも `register` と `release()` の組み合わせを残しているため、この問題は解消しません。
- diff に含まれるJavadocによると、`SimpleJobOperator` は6.0から非推奨で、`TaskExecutorJobOperator` の使用が推奨されています。削除は6.2以降の予定です。ただし、`TaskExecutorJobOperator` に乗り換えてもこのバグの回避策にはなりません。

## バグの発生タイミング

- **バグの発生を確認したバージョン**: Spring Batch 6.0.6、および `main`（6.1.0-SNAPSHOT、[cacd319ec](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9) 時点）
- **バグが発生したコミット**: issue と diff からは特定できません。上記の cacd319ec は報告者が再現を確認した時点のコミットであり、バグが混入したコミットではありません。
- **修正の対象バージョン**: マイルストーンは 6.1.1 です。`for: backport-to-6.0.x` ラベルが付いているため 6.0.x 系へのバックポートも対象と考えられますが、具体的なバージョンは入力からは確認できません。
