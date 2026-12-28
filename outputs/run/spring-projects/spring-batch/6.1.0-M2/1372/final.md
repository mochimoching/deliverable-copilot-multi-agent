*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:17:32に生成されました。*

# リモートチャンキングの実装が同一ジョブの並列実行をサポートしていない

## 課題概要

リモートチャンキングを使うジョブを、異なるパラメータで同時に実行すると、**別のジョブインスタンス宛ての応答メッセージを受け取ってしまう**不具合です（[#1372](https://github.com/spring-projects/spring-batch/issues/1372)、旧 [BATCH-2228](https://jira.spring.io/browse/BATCH-2228?redirect=false)）。応答チャネルを共有しているジョブ同士が、互いの応答を奪い合います。

issue 本文では「同じジョブインスタンスの並列実行」と書かれていますが、起票者が後のコメントで「**異なるジョブインスタンス**の並列実行」と訂正しています。この要約では訂正後の表現を使います。

### 前提となる用語

| 用語 | 補足 |
|---|---|
| リモートチャンキング | マネージャーがアイテムを読み込んでチャンク単位でワーカーに送り、ワーカーが処理と書き込みを行う方式です。ワーカーは処理結果を応答メッセージとして返します。 |
| `ChunkMessageChannelItemWriter` | マネージャー側で使う `ItemWriter` です。DB などに書き込む代わりに、チャンクをメッセージとして送信し、ワーカーからの応答を集めます。 |
| `PollableChannel` | 受信側が自分でメッセージを取りに行くチャネルです。代表例は `QueueChannel` です。メッセージは、誰かが取り出すまでチャネルにたまります。 |
| `SubscribableChannel` | 登録済みの購読者にメッセージが渡されるチャネルです。代表例は `DirectChannel` です。チャネル自体はメッセージをためず、届いた時点で、登録済みの受け取り処理（購読者）を呼び出します。 |

### 修正前の動作

次の図は、ジョブ 2 宛ての応答をジョブ 1 が取り出してしまう例です。

```plantuml
@startuml
title 修正前：共有チャネルから先着順に応答を取り出す
participant "ジョブ1の\nChunkMessageChannelItemWriter" as W1
participant "ジョブ2の\nChunkMessageChannelItemWriter" as W2
queue "応答チャネル\n(PollableChannel)" as Q
participant "ワーカー" as WK

W1 -> WK : チャンク送信（ジョブインスタンスID=1）
W2 -> WK : チャンク送信（ジョブインスタンスID=2）
WK -> Q : 応答（ID=2）
W1 -> Q : receive()
Q --> W1 : 応答（ID=2）
note over W1 : IDが一致せず\nIllegalStateException
W2 -> Q : receive()
note over W2, Q : ID=2の応答は\nすでに取り出されている
@enduml
```

### 経緯

- **2014年**：メンテナーが、ジョブ実行ごとにメッセージをフィルタリングする仕組みは Spring Batch にはなく、Spring Integration 側のコンポーネントで開発者が設定すべきものだとコメントしました。今回の修正で、この振り分けをフレームワーク側が担うようになりました。
- **2023年**：`ChunkMessageChannelItemWriter` をステップスコープにする案が示され、利用者が[再現用サンプル](https://github.com/Vanguard-Fx/SpringBatchRemoteChunking)を提供しました。
- **2026年**：メンテナーが [#4133](https://github.com/spring-projects/spring-batch/issues/4133) との類似を指摘し、`SubscribableChannel` を使う形で 6.1 で対応する予定だと表明しました。

## 原因

`ChunkMessageChannelItemWriter` の `getNextResult()` が、共有の応答チャネル（`PollableChannel`）から、**宛先を区別せずに先頭のメッセージを取り出していた**ことが原因です。

ジョブインスタンス ID の照合は行われていましたが、タイミングはメッセージを取り出した後でした。そのため、不一致は `IllegalStateException`（`Message contained wrong job instance id ...`）として検出されるだけで、応答を本来の宛先に渡し直す処理はありませんでした。

コードから推測すると、影響は双方のジョブに及びます。

- 他ジョブの応答を取り出した側は、例外が発生します。
- 応答を奪われた側は、届くはずの応答を受け取れず、待ち続けるかタイムアウトすると考えられます。

リモートチャンキングのジョブを並列実行していて、ログに `Message contained wrong job instance id` が出ている場合は、この不具合を疑ってください。同じ時間帯に別のジョブが応答待ちでタイムアウトしている場合も同様です。

## 対応方針

[修正コミット cc7c346](https://github.com/spring-projects/spring-batch/commit/cc7c3464ecd0663e82dea5439165413be0a15aa3) により、応答を**ジョブインスタンス ID ごとに振り分けてから受け取る**方式に変わりました。

### 応答の振り分け

`ChunkMessageChannelItemWriter` に、振り分けを担う内部クラス `ReplyRouter` が追加されました。

1. 届いた応答は、`ReplyRouter` がジョブインスタンス ID 別のキューに入れます。
2. `getNextResult()` は、自分のジョブインスタンス ID のキューだけを待ちます。

応答チャネル 1 つにつき振り分け役は 1 つなので、複数の writer が同じチャネルを共有できます。

```plantuml
@startuml
title 修正後：ジョブインスタンスIDごとに応答を振り分ける
participant "ジョブ1の\nChunkMessageChannelItemWriter" as W1
participant "ジョブ2の\nChunkMessageChannelItemWriter" as W2
participant "ReplyRouter" as R
participant "応答チャネル\n(SubscribableChannel)" as C
participant "ワーカー" as WK

W1 -> R : ID=1のキューで待機
W2 -> R : ID=2のキューで待機
WK -> C : 応答（ID=2）
C -> R : onReply()
R --> W2 : ID=2のキューから応答
WK -> C : 応答（ID=1）
C -> R : onReply()
R --> W1 : ID=1のキューから応答
@enduml
```

### 修正前後の比較

| 項目 | 修正前 | 修正後 |
|---|---|---|
| 応答チャネルの型 | `PollableChannel` | `SubscribableChannel` |
| 他ジョブ宛ての応答 | 取り出した後に `IllegalStateException` | 該当するジョブインスタンスのキューに入る |
| ID のない応答 | `IllegalStateException` | 警告ログを出力し、キューには入れない |

### アップグレード時の影響

6.1.0-M2 以降に上げる場合、リモートチャンキングのマネージャー側で応答チャネルに `QueueChannel` などの `PollableChannel` を渡していれば、**設定の変更が必要です**。ジョブを同時実行していなくても対象です。

- **Java 設定**：`ChunkMessageChannelItemWriter` の `setReplyChannel()` と、`RemoteChunkingManagerStepBuilder` の `inputChannel()` は、引数が `SubscribableChannel` になりました。`QueueChannel` を渡しているコードは型が合わなくなるため、`DirectChannel` などに変更します。サンプルの `ManagerConfiguration` も同じ変更を行っています。

  ```java
  // 修正前
  @Bean
  public QueueChannel replies() {
      return new QueueChannel();
  }

  // 修正後
  @Bean
  public DirectChannel replies() {
      return new DirectChannel();
  }
  ```

- **XML 設定**：応答チャネルから `<int:queue/>` を外し、`<int:channel id="replies"/>` とします。公式ドキュメントの `externalizing-execution.adoc` も、Java と XML の両方の例がこの形に更新されました。
- **応答をポーリングで受けている構成**：`MessageSourcePollerInterceptor` を応答チャネルに付けて JMS から応答を取りに行く設定などが該当します。この設定は `message-driven-channel-adapter`（JMS のメッセージが届くと、それをチャネルへ流し込むアダプター）に置き換えます。JMS を使うテスト設定でも同じ置き換えが行われました。
- **writer のスコープ**：ジョブを並列実行する場合は、`ChunkMessageChannelItemWriter` の Bean に `@StepScope` を付け、ステップ実行ごとに別の writer を使ってください。ステップスコープにすると、ステップ実行ごとに Bean が作られ、writer が持つ状態がジョブ間で混ざりません。これは追加されたテストの Javadoc の記載に基づくもので、1 つの writer を複数のジョブで共有しても安全かどうかは diff から確認できません。
- **他ジョブの応答が混ざった場合の動作**：修正後は、他ジョブの応答が混ざっても例外になりません。自分の応答が足りない場合にだけタイムアウトで失敗します。

### issue と diff の相違点

- **修正範囲**：リモートパーティショニング側（`MessageChannelPartitionHandler` と推測）の修正は、この diff には含まれていません。利用している場合は [#4133](https://github.com/spring-projects/spring-batch/issues/4133) を確認してください。issue の最後のコメントでは「両方のクラスに同じ修正」を含める予定とされています。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**：3.0.0（issue の「影響を受けるバージョン」の記載による）。ほかのバージョンが該当するかどうかは記載がありません。
- **バグが発生したコミット**：入力情報からは特定できません。

参考として、修正に関する情報は次のとおりです。

- **修正コミット**：[cc7c3464ecd0](https://github.com/spring-projects/spring-batch/commit/cc7c3464ecd0663e82dea5439165413be0a15aa3)
- **修正マイルストーン**：6.1.0-M2
