## 課題概要

`ChunkOrientedStep` を実行しているスレッドが割り込まれると、未処理のアイテムが残っていても、ステップとジョブが `COMPLETED` で終了するバグです（[#5639](https://github.com/spring-projects/spring-batch/issues/5639)）。ジョブインスタンスが完了扱いになるため再起動できず、残りのアイテムは処理されないままになります。

業務で問題になりやすいのは、コンテナのシャットダウン時です。たとえば `DefaultMessageListenerContainer` は、破棄されるときにリスナースレッドへ割り込みます。このスレッド上でジョブを実行していると、入力の一部しか処理していないジョブが「正常完了」と記録されます。

### 該当するステップ

影響の有無は、`StepBuilder` のどちらの `chunk` メソッドでステップを構築したかで見分けられます。

| 構築方法 | ステップの実装 | 割り込み時の終了状態 | 再起動 |
|---|---|---|---|
| `chunk(int)` | `ChunkOrientedStep` | `COMPLETED`（バグ） | 不可 |
| `chunk(int, PlatformTransactionManager)` | `TaskletStep` | `STOPPED`（期待どおり） | 可 |

### 用語の補足

- **スレッドの割り込み**: `Thread.interrupt()` で、スレッドに中断を要求するJavaの仕組みです。スレッドが強制終了されるわけではなく、実行中の処理側が割り込みを確認して止まる必要があります。
- **チャンク境界**: 1つのチャンクの処理が終わり、次のチャンクに進む前の区切りです。
- **割り込みポリシー**: ステップを中断すべきかを判定する部品です。中断すべき場合は `JobInterruptedException` をスローします。
- **`COMPLETED` と `STOPPED`**: `COMPLETED` のジョブインスタンスは完了済みとみなされ、再起動できません。`STOPPED` であれば、最後のコミットから再起動できます。

### 再現結果

issueでは、1,000件の入力をチャンクサイズ10で処理するジョブを専用スレッドで開始し、300ms後にそのスレッドへ割り込んで比較しています。

| ジョブ | ステップの実装 | ジョブ／ステップの状態 | 読み取り／書き込み件数（全1,000件） |
|---|---|---|---|
| `chunkOrientedJob` | `ChunkOrientedStep` | `COMPLETED`／`COMPLETED` | 60／60 |
| `taskletJob` | `TaskletStep` | `STOPPED`／`STOPPED` | 110／110 |

この事象は、6.0.6と`main`のそれぞれで5回中5回発生しています。読み取り件数は実行ごとに異なります。

## 原因

`ChunkOrientedStep` が割り込みを検知してループを抜ける際に、「停止要求による終了である」という印を `StepExecution` に付けていなかったことが原因です。次の流れで `COMPLETED` になります。

1. `doExecute` は `while (... moreItems() && !interrupted(stepExecution))` でチャンク処理を繰り返します（[ChunkOrientedStep.java#L448](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L448)）。
2. `interrupted()` は、割り込みポリシーがスローした `JobInterruptedException` をキャッチし、停止の印を付けずに `true` を返します（[L825-L835](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L825-L835)）。これによりループは終了しますが、例外は呼び出し元に伝わりません。
3. `AbstractStep.execute` が `doExecute` の後で `JobInterruptedException` をスローするのは、`isTerminateOnly()` が設定されている場合だけです。設定されていないため、ステップは `COMPLETED` に更新されます（[AbstractStep.java#L252-L265](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L252-L265)）。

一方、`TaskletStep` では同じポリシーの例外がそのまま伝播するため（[TaskletStep.java#L282](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/tasklet/TaskletStep.java#L282)）、`AbstractStep` は `STOPPED` を記録します。

なお、`ChunkOrientedStep` でも、アイテムの並行処理中の割り込みは、コミット cacd319ec（[#4431](https://github.com/spring-projects/spring-batch/issues/4431)）で `setTerminateOnly()` を呼び出すようになっていました（[L692-L699](https://github.com/spring-projects/spring-batch/blob/cacd319ec198cad1916b33c31287be67a03495a9/spring-batch-core/src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java#L692-L699)）。逐次処理のパスには同様の対応がなく、問題が残っていました。

次の図は、修正前後の動作の違いを示したものです。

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

## 対応方針

### 修正内容

issueでは、次の2つの修正案が挙げられていました。

- `interrupted()` が `true` を返す前に `stepExecution.setTerminateOnly()` を呼び出す
- ループの後で例外を再スローする

[PR #5641](https://github.com/spring-projects/spring-batch/pull/5641) の差分では、前者が採用されています。`ChunkOrientedStep`（`ChunkOrientedStep.java`）の `interrupted()` で、`JobInterruptedException` をキャッチした箇所に1行追加されました。

```java
catch (JobInterruptedException exception) {
    stepExecution.setTerminateOnly(); // 追加
    return true;
}
```

これにより、ループを抜けた後に `AbstractStep` が停止要求を認識し、ステップを `STOPPED` として記録します。`AbstractStep` と `TaskletStep` は変更されていません。

### 追加されたテスト

`testStepStopsWhenItsThreadIsInterrupted` が追加されました。6件の入力をチャンクサイズ3で処理し、最初のチャンクの書き込み中にスレッドへ割り込んで、次の点を確認しています。

- ステップの状態と終了コードが `STOPPED` であること
- 書き込み件数が、最初のチャンク分の3件であること

### issue本文とdiffの照合結果

修正方針に齟齬はありません。ただし、検証範囲は異なります。issueの再現コードがジョブの状態を確認しているのに対し、PRのテストが確認しているのはステップの状態です。ジョブの状態や、停止後に実際に再起動する動作は、このテストの対象に含まれていません。

### 利用者への影響

- **終了状態の変化**: 修正後は、割り込まれたステップが `COMPLETED` ではなく `STOPPED` で終わります。終了状態によって後続処理や監視通知を分けている場合は、`STOPPED` の扱いを確認しておくとよいでしょう。
- **修正版をすぐに適用できない場合**: issueでは回避策として、例外をスローする前に `stepExecution.setTerminateOnly()` を呼び出す割り込みポリシーを、`ChunkOrientedStepBuilder.interruptionPolicy(...)` に渡す方法が紹介されています。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.6、およびコミット cacd319ec 時点の `main`（6.1.0-SNAPSHOT）で発生が確認されています。6.0.5以前で発生するかどうかは、issueに記載がありません。
- **バグが発生したコミット**: バグが混入したコミットは、issueとdiffからは特定できません。報告者が発生を確認した `main` のコミットは [cacd319ec](https://github.com/spring-projects/spring-batch/commit/cacd319ec198cad1916b33c31287be67a03495a9) ですが、これは混入元を示すものではありません。
- **修正対象のバージョン**: マイルストーンは6.1.0です。6.0.xへのバックポート用ラベル（`for: backport-to-6.0.x`）も付いていますが、実施状況は入力からは確認できません。
