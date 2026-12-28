## 課題概要

リモートチャンキングを使うジョブを、異なるパラメータで同時に実行すると、**別のジョブインスタンス宛ての応答メッセージを受け取ってしまう**不具合です（[#1372](https://github.com/spring-projects/spring-batch/issues/1372)、旧 [BATCH-2228](https://jira.spring.io/browse/BATCH-2228?redirect=false)）。応答チャネルを共有しているジョブ同士が、互いの応答を奪い合います。

issue 本文では「同じジョブインスタンスの並列実行」と書かれていますが、起票者が後のコメントで「**異なるジョブインスタンス**の並列実行」と訂正しています。この要約では訂正後の表現を使います。

### 前提となる用語

| 用語 | 補足 |
|---|---|
| リモートチャンキング | マネージャーがアイテムを読み込んでチャンク単位でワーカーに送り、ワーカーが処理と書き込みを行う方式です。ワーカーは処理結果を応答メッセージとして返します。 |
| `ChunkMessageChannelItemWriter` | マネージャー側で使う `ItemWriter` です。DB などに書き込む代わりに、チャンクをメッセージとして送信し、ワーカーからの応答を集めます。 |
| ジョブインスタンス | ジョブ名と、識別用のジョブパラメータの組み合わせで決まる論理的な実行単位です。実際に起動した 1 回ごとの実行は「ジョブ実行」と呼びます。 |
| `PollableChannel` | 受信側が自分でメッセージを取りに行くチャネルです。代表例は `QueueChannel` です。 |
| `SubscribableChannel` | 登録済みの購読者にメッセージが渡されるチャネルです。代表例は `DirectChannel` です。 |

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

- **2014年**：メンテナーが、ジョブ実行ごとにメッセージをフィルタリングする仕組みは Spring Batch にはなく、Spring Integration 側のコンポーネントで開発者が設定すべきものだとコメントしました。
- **2023年**：`ChunkMessageChannelItemWriter` をステップスコープにする案が示され、利用者が[再現用サンプル](https://github.com/Vanguard-Fx/SpringBatchRemoteChunking)を提供しました。
- **2026年**：メンテナーが [#4133](https://github.com/spring-projects/spring-batch/issues/4133) との類似を指摘し、`SubscribableChannel` を使う形で 6.1 で対応する予定だと表明しました。

## 原因

`ChunkMessageChannelItemWriter` の `getNextResult()` が、共有の応答チャネル（`PollableChannel`）から、**宛先を区別せずに先頭のメッセージを取り出していた**ことが原因です。

ジョブインスタンス ID の照合は行われていましたが、タイミングはメッセージを取り出した後でした。そのため、不一致は `IllegalStateException`（`Message contained wrong job instance id ...`）として検出されるだけで、応答を本来の宛先に渡し直す処理はありませんでした。

コードから推測すると、影響は双方のジョブに及びます。

- 他ジョブの応答を取り出した側は、例外が発生します。
- 応答を奪われた側は、届くはずの応答を受け取れず、待ち続けるかタイムアウトすると考えられます。

## 対応方針

[修正コミット cc7c346](https://github.com/spring-projects/spring-batch/commit/cc7c3464ecd0663e82dea5439165413be0a15aa3) により、応答を**ジョブインスタンス ID ごとに振り分けてから受け取る**方式に変わりました。

### 応答の振り分け

`ChunkMessageChannelItemWriter` に、振り分けを担う内部クラス `ReplyRouter` が追加されました。

1. `setReplyChannel()` で応答チャネルを設定すると、そのチャネルに対応する `ReplyRouter` が購読者として登録されます。
2. 届いた応答は、`ReplyRouter` がジョブインスタンス ID 別のキューに入れます。
3. `getNextResult()` は、自分のジョブインスタンス ID のキューだけを待ちます。
4. `close()` で、そのジョブインスタンス ID のキューを破棄します。

`ReplyRouter` は、writer がいくつあっても 1 つの応答チャネルにつき 1 つしか作られません。`DirectChannel` は各メッセージを 1 つの購読者にだけ渡すため、writer ごとに購読すると、再び応答の奪い合いが起きるからです。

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
| 応答の受け取り方 | 共有チャネルから先着順に取り出す | 自分のジョブインスタンス ID のキューから取り出す |
| 他ジョブ宛ての応答 | 取り出した後に `IllegalStateException` | 該当するジョブインスタンスのキューに入る |
| ID のない応答 | `IllegalStateException` | 警告ログを出力し、キューには入れない |
| 設定例 | `QueueChannel` | `DirectChannel` |

### アップグレード時の影響

公開 API の引数の型が変わるため、**リモートチャンキングのマネージャー側の設定を見直す必要があります**。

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
- **応答をポーリングで受けている構成**：チャネルにメッセージが送り込まれる形への見直しが必要になると考えられます。JMS を使うテスト設定では、ポーリング用のインターセプターが `message-driven-channel-adapter` に置き換えられました。
- **writer のスコープ**：追加されたテストの Javadoc には、`ChunkMessageChannelItemWriter` はステップスコープにすべきだと書かれています。テストで確認されているのは、**別々の writer が応答チャネルを共有する**場合です。1 つの writer を複数のジョブで共有しても安全になった、とは diff から確認できません。

### テストでの確認内容

- 応答チャネルを共有する 2 つの writer が、応答の到着順が前後しても、それぞれ自分の応答を受け取ることを確認するテストが追加されました。
- 既存の統合テストでは、他ジョブの応答が混ざった場合の期待値が「wrong job」のエラーから「timed out」に変わりました。他ジョブの応答は無視され、自分の応答が足りない場合にだけタイムアウトで失敗します。

### issue と diff の相違点

- **修正範囲**：issue の最後のコメントでは「両方のクラスに同じ修正」を含める予定とされています。文脈上、もう一方は [#4133](https://github.com/spring-projects/spring-batch/issues/4133) の対象で、`MessageChannelPartitionHandler` を指すと推測されます。しかし、この diff に含まれるのは `ChunkMessageChannelItemWriter` 側の修正だけで、もう一方の対応状況は確認できません。
- **振り分けの責任**：2014年のコメントでは開発者が設定すべきものとされていましたが、今回の修正ではフレームワーク側が担うようになりました。矛盾ではなく、方針の変化と考えられます。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**：3.0.0（issue の「影響を受けるバージョン」の記載による）。ほかのバージョンが該当するかどうかは記載がありません。
- **バグが発生したコミット**：入力情報からは特定できません。

参考として、修正に関する情報は次のとおりです。

- **修正コミット**：[cc7c3464ecd0](https://github.com/spring-projects/spring-batch/commit/cc7c3464ecd0663e82dea5439165413be0a15aa3)
- **修正マイルストーン**：6.1.0-M2
