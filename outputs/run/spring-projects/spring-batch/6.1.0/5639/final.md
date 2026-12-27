*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:07:09に生成されました。*

# ChunkOrientedStepのスレッドが割り込まれると、未処理のアイテムを残したままCOMPLETEDで終了する

## 課題概要

`ChunkOrientedStep` を実行しているスレッドが割り込まれると、未処理のアイテムが残っていても、ステップとジョブが `COMPLETED` で終了するバグです（[#5639](https://github.com/spring-projects/spring-batch/issues/5639)）。ジョブインスタンスが完了扱いになるため再起動できず、残りのアイテムは処理されないままになります。

スレッドの割り込みとは、`Thread.interrupt()` で、スレッドに中断を要求するJavaの仕組みです。スレッドが強制終了されるわけではなく、実行中の処理側が割り込みを確認して止まる必要があります。

業務で問題になりやすいのは、コンテナのシャットダウン時です。たとえば `DefaultMessageListenerContainer` は、破棄されるときにリスナースレッドへ割り込みます。このスレッド上でジョブを実行していると、入力の一部しか処理していないジョブが「正常完了」と記録されます。

### 該当するステップ

影響の有無は、`StepBuilder` のどちらの `chunk` メソッドでステップを構築したかで見分けられます。

| 構築方法 | ステップの実装 | 割り込み時の終了状態 | 再起動 |
|---|---|---|---|
| `chunk(int)` | `ChunkOrientedStep` | `COMPLETED`（バグ） | 不可 |
| `chunk(int, PlatformTransactionManager)` | `TaskletStep` | `STOPPED`（期待どおり） | 可 |

`STOPPED` であれば、最後のコミットから再起動できます。

### 再現結果

issueでは、1,000件の入力をチャンクサイズ10で処理するジョブを専用スレッドで開始し、300ms後にそのスレッドへ割り込んで比較しています。

| ジョブ | ステップの実装 | ジョブ／ステップの状態 | 読み取り／書き込み件数（全1,000件） |
|---|---|---|---|
| `chunkOrientedJob` | `ChunkOrientedStep` | `COMPLETED`／`COMPLETED` | 60／60 |
| `taskletJob` | `TaskletStep` | `STOPPED`／`STOPPED` | 110／110 |

この事象は、6.0.6と`main`のそれぞれで5回中5回発生しています。読み取り件数は実行ごとに異なります。

## 原因

`ChunkOrientedStep` が割り込みを検知してループを抜ける際に、`StepExecution` の `terminateOnly` フラグを立てていなかったことが原因です。`terminateOnly` は、ステップを停止扱いで終わらせるよう伝えるフラグです。`setTerminateOnly()` で立て、`isTerminateOnly()` で確認します。次の流れで `COMPLETED` になります。

1. `doExecute` は `while (... moreItems() && !interrupted(stepExecution))` でチャンク処理を繰り返します（[ChunkOrientedStep.java#L448](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L448)）。
2. `interrupted()` は、割り込みポリシーがスローした `JobInterruptedException` をキャッチし、`terminateOnly` フラグを立てずに `true` を返します（[L825-L835](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L825-L835)）。これによりループは終了しますが、例外は呼び出し元に伝わりません。

   割り込みポリシーとは、ステップを中断すべきかを判定する部品です。中断すべき場合は `JobInterruptedException` をスローします。
3. `AbstractStep.execute` が `doExecute` の後で `JobInterruptedException` をスローするのは、`isTerminateOnly()` が設定されている場合だけです。設定されていないため、ステップは `COMPLETED` に更新されます（[AbstractStep.java#L252-L265](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L252-L265)）。

一方、`TaskletStep` では同じポリシーの例外がそのまま伝播するため（[TaskletStep.java#L282](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/tasklet/TaskletStep.java#L282)）、`AbstractStep` は `STOPPED` を記録します。

なお、`ChunkOrientedStep` でも、アイテムの並行処理（ステップに `TaskExecutor` を設定し、チャンク内のアイテムを複数スレッドで処理する場合）中の割り込みは、[#4431](https://github.com/spring-projects/spring-batch/issues/4431) で対応済みでした。その対応（コミット [cacd319ec](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9)）では、`setTerminateOnly()` を呼び出しています（[L692-L699](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L692-L699)）。逐次処理のパスには同様の対応がなく、問題が残っていました。

## 対応方針

### 修正内容

issueでは、次の2つの修正案が挙げられていました。

- `interrupted()` が `true` を返す前に `stepExecution.setTerminateOnly()` を呼び出す
- ループの後で例外を再スローする

[PR [#5641](https://github.com/spring-projects/spring-batch/issues/5641)](https://github.com/spring-projects/spring-batch/pull/5641) の差分では、前者が採用されています。`ChunkOrientedStep`（`ChunkOrientedStep.java`）の `interrupted()` で、`JobInterruptedException` をキャッチした箇所に1行追加されました。

```java
catch (JobInterruptedException exception) {
    stepExecution.setTerminateOnly(); // 追加
    return true;
}
```

これにより、ループを抜けた後に `AbstractStep` が停止要求を認識し、ステップを `STOPPED` として記録します。`AbstractStep` と `TaskletStep` は変更されていません。

修正前後で変わるのは `setTerminateOnly()` の呼び出しの有無だけで、その結果 `AbstractStep` の判定が変わります。

```plantuml
@startuml
participant "実行スレッド" as Thread
participant "AbstractStep" as Abstract
participant "ChunkOrientedStep" as Chunk
participant "割り込みポリシー" as Policy

Thread -> Abstract : execute(stepExecution)
Abstract -> Chunk : doExecute(stepExecution)
Chunk -> Chunk : チャンクを処理
note over Thread : 処理中に割り込まれる
Chunk -> Chunk : interrupted(stepExecution)
Chunk -> Policy : checkInterrupted(stepExecution)
Policy --> Chunk : JobInterruptedException

alt 修正前
  Chunk -> Chunk : true を返しループを抜ける
  Chunk --> Abstract : 正常に戻る
  Abstract -> Abstract : isTerminateOnly() は false
  Abstract -> Abstract : COMPLETED に更新（再起動不可）
else 修正後
  Chunk -> Chunk : setTerminateOnly() を呼び出す
  Chunk -> Chunk : true を返しループを抜ける
  Chunk --> Abstract : 正常に戻る
  Abstract -> Abstract : isTerminateOnly() は true
  Abstract -> Abstract : JobInterruptedException をスロー
  Abstract -> Abstract : STOPPED を記録（再起動可）
end
@enduml
```

### 追加されたテスト

`testStepStopsWhenItsThreadIsInterrupted` が追加されました。6件の入力をチャンクサイズ3で処理し、最初のチャンクの書き込み中にスレッドへ割り込んで、次の点を確認しています。

- ステップの状態と終了コードが `STOPPED` であること
- 書き込み件数が、最初のチャンク分の3件であること

このテストが確認しているのはステップの状態までです。ジョブの状態と、停止後の再起動は確認していません。

### 利用者への影響

- **確認すべき対象**: `chunk(int)` で構築したステップを、シャットダウン時などに割り込まれうるスレッドで実行しているジョブです。
- **過去の実行**: 今回の修正は、記録済みの状態を直すものではありません。割り込みが疑われる実行は、`COMPLETED` でも読み取り／書き込み件数を想定件数と照合してください。
- **終了状態の変化**: 修正後は、割り込まれたステップが `COMPLETED` ではなく `STOPPED` で終わります。終了状態によって後続処理や監視通知を分けている場合は、`STOPPED` の扱いを確認しておくとよいでしょう。
- **修正版をすぐに適用できない場合**: issueでは、割り込みポリシーを使う回避策が紹介されています。`StepInterruptionPolicy` を実装した独自のポリシーを用意し、中断を検知したら `stepExecution.setTerminateOnly()` を呼んでから `JobInterruptedException` をスローします。それを `ChunkOrientedStepBuilder.interruptionPolicy(...)` に渡します。

  次のコードは、この回避策を説明するために本要約で作成した例です。issueに掲載されたものではなく、動作確認もしていません。中断の判定は、標準の `ThreadStepInterruptionPolicy` に任せています。

  ```java
  StepInterruptionPolicy defaultPolicy = new ThreadStepInterruptionPolicy();
  StepInterruptionPolicy policy = stepExecution -> {
      try {
          defaultPolicy.checkInterrupted(stepExecution);
      }
      catch (JobInterruptedException exception) {
          stepExecution.setTerminateOnly();
          throw exception;
      }
  };
  // chunk(int) が返す ChunkOrientedStepBuilder に設定する
  chunkOrientedStepBuilder.interruptionPolicy(policy);
  ```

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.6、およびコミット cacd319ec 時点の `main`（6.1.0-SNAPSHOT）で発生が確認されています。6.0.5以前で発生するかどうかは、issueに記載がありません。
- **バグが発生したコミット**: バグが混入したコミットは、issueとdiffからは特定できません。報告者が発生を確認した `main` のコミットは [cacd319ec](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9) ですが、これは混入元を示すものではありません。
- **修正対象のバージョン**: マイルストーンは6.1.0です。6.0.xへのバックポート用ラベル（`for: backport-to-6.0.x`）も付いていますが、6.0.xのどのバージョンに修正が入るかは、issueとPRの差分からは分かりません。6.0.xを使っている場合は、リリースノートで [#5639](https://github.com/spring-projects/spring-batch/issues/5639) の有無を確認してください。
