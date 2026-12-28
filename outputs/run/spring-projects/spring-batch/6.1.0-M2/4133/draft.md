## 課題概要

リモートパーティショニングで複数のジョブを並行実行すると、ワーカーの完了応答が**別のジョブに渡ってしまう**バグです（[#4133](https://github.com/spring-projects/spring-batch/issues/4133)）。タイトルは「リスナーの呼び出し順序の誤り」ですが、実態は応答の取り違えです。

**リモートパーティショニングとは**: マネージャーがステップの処理対象を複数のパーティションに分割し、Kafkaなどのメッセージング基盤を介して別プロセスのワーカーに処理させる方式です。応答チャネルを使う構成では、マネージャーは全ワーカーの応答が集約されるのを待ってから次へ進みます。

報告された現象は次のとおりです（マネージャー1つ、ワーカー3つの構成）。

| 順番 | 出来事 | 期待される動作 | 実際の動作 |
|---|---|---|---|
| 1 | 長時間かかるジョブ1を開始し、続けて短時間で終わるジョブ2を開始 | - | - |
| 2 | ジョブ2のワーカーが先に完了 | ジョブ2の`afterJob`が呼ばれる | **ジョブ1**の`afterJob`が呼ばれる（ワーカーはまだ処理中） |
| 3 | ジョブ1のワーカーが完了 | ジョブ1の`afterJob`が呼ばれる | **ジョブ2**の`afterJob`が呼ばれる |

影響はリスナーにとどまりません。後続ステップがある場合は、それも誤って呼び出されると報告されています。つまり、ワーカーの処理が終わっていないのに、その結果を前提とする後続ステップが動き出すおそれがあります。

修正前の取り違えの流れを図にすると、次のようになります。

```plantuml
@startuml
title 修正前: 応答が別ジョブに渡る例
participant "ジョブ1の\nマネージャースレッド" as M1
participant "ジョブ2の\nマネージャースレッド" as M2
queue "共有の応答チャネル\n(QueueChannel)" as Q
participant "アグリゲーター" as A
participant "ワーカー" as W

M1 -> W : ジョブ1の処理を依頼（長時間）
M1 -> Q : 応答を待つ
M2 -> W : ジョブ2の処理を依頼（短時間）
M2 -> Q : 応答を待つ
W -> A : ジョブ2の完了応答
A -> Q : ジョブ2の集約結果
Q -> M1 : ジョブ2の集約結果を渡してしまう
note over M1 : ジョブ1が完了扱いになり\nジョブ1のafterJobが実行される
W -> A : ジョブ1の完了応答
A -> Q : ジョブ1の集約結果
Q -> M2 : ジョブ1の集約結果を渡してしまう
note over M2 : ジョブ2のafterJobが実行される
@enduml
```

## 原因

並行するジョブが同じ`MessageChannelPartitionHandler`を共有している場合に、**1つの応答チャネル（`QueueChannel`）から、どのジョブ宛てかを確認せずに応答を取り出していた**ためです。

`QueueChannel`は`PollableChannel`の一種で、受信側がキューからメッセージを取りに行くチャネルです。先に入ったものから順に取り出されるため、ジョブ2の集約結果を、ジョブ1のマネージャースレッドが受け取ることがありえます。

問題の箇所は次のように切り分けられます。

- **送信と集約は正常**: 依頼メッセージには、以前から「ジョブ実行ID:ステップ名」の相関IDが付いていました。相関IDとは、関連するメッセージ同士を対応付けるための識別子です。報告者も、応答を集約するSpring Integrationのコンポーネント`AggregatingMessageHandler`を調べ、完了メッセージがジョブ2のみに関するものだったことを確認しています。
- **集約後の受け取りに問題**: 集約結果を受け取る際に、この相関IDを照合していませんでした。

なお、`JobExecutionListener`をジョブスコープやステップスコープにしても解決しないと、メンテナーがコメントしています。一方、修正前の`MessageChannelPartitionHandler`のJavadocには、複数のステップインスタンスで共有するとメッセージが混ざる可能性があるため、**ハンドラー**をステップスコープまたはジョブスコープにすることを推奨する注意書きがありました。リスナーのスコープとは別の話です。

## 対応方針

応答を相関IDで振り分け、依頼元のジョブに確実に届くようにします（[修正コミット 8c2d5a49f24b](https://github.com/spring-projects/spring-batch/commit/8c2d5a49f24b8a2b7bbddb9720068ef0c3a0136a)）。破壊的変更を伴うため、v6.0には含まれず、6.1.0-M2で対応されました。

### 変更内容

**`MessageChannelPartitionHandler`（修正の中心）**

- 応答チャネルの型を`PollableChannel`から`SubscribableChannel`に変更し、未設定時のデフォルトも`QueueChannel`から`DirectChannel`に変更しました。`SubscribableChannel`は、メッセージが届くと、登録済みの購読者に渡すチャネルです。
- ジョブごとの待機用キューを、相関IDをキーとするマップ`pendingReplies`で管理します。届いた応答は、相関IDが一致するキューに入れられます。
- 待機用キューは依頼の送信前に登録し、処理終了時に（例外発生時も含めて）削除します。
- 対応する待機がない応答は、警告ログを出力し、どのジョブにも渡しません。
- 待ち時間は、引き続き`MessagingTemplate`の受信タイムアウトに従います。値が負の場合は無期限に待ちます。

**その他**

- `RemotePartitioningManagerStepBuilder`が応答の集約用に内部で生成するチャネルも、`QueueChannel`から`DirectChannel`に変更しました。
- リファレンスの`externalizing-execution.adoc`では、Java設定とXML設定の両方の例を新しいチャネルに合わせて更新しました。
- 並行する2つのジョブで、後から開始したジョブが先に完了しても応答が混ざらないことを確認する回帰テストが追加されました。

| 項目 | 修正前 | 修正後 |
|---|---|---|
| 応答チャネルの型 | `PollableChannel` | `SubscribableChannel` |
| デフォルト実装 | `QueueChannel` | `DirectChannel` |
| 応答の受け取り方 | 共有キューから順に取り出す | 相関IDでジョブごとのキューに振り分ける |
| 並行ジョブでのハンドラー共有 | 非推奨（ステップ／ジョブスコープを推奨） | 安全に共有できるとJavadocに明記 |

```plantuml
@startuml
title 修正後: 相関IDで応答を振り分ける
participant "ジョブ1の\nマネージャースレッド" as M1
participant "ジョブ2の\nマネージャースレッド" as M2
participant "MessageChannel\nPartitionHandler\n(pendingReplies)" as H
participant "共有の応答チャネル\n(DirectChannel)" as C
participant "アグリゲーター" as A
participant "ワーカー" as W

M1 -> H : ジョブ1の待機用キューを登録
M1 -> W : ジョブ1の処理を依頼（長時間）
M2 -> H : ジョブ2の待機用キューを登録
M2 -> W : ジョブ2の処理を依頼（短時間）
W -> A : ジョブ2の完了応答
A -> C : ジョブ2の集約結果
C -> H : 購読者に通知
H -> M2 : 相関IDが一致するジョブ2へ
note over M2 : ジョブ2のafterJobが実行される
W -> A : ジョブ1の完了応答
A -> C : ジョブ1の集約結果
C -> H : 購読者に通知
H -> M1 : 相関IDが一致するジョブ1へ
note over M1 : ジョブ1のafterJobが実行される
@enduml
```

### アップグレード時の確認ポイント

- **Java設定**: `setReplyChannel`の引数が`SubscribableChannel`に変わりました。`QueueChannel`を渡しているコードは、`DirectChannel`などへの変更が必要です。
- **XML設定**: 応答チャネルに`<int:queue/>`を指定している場合は見直しが必要です。更新後のリファレンスでは、`<int:channel id="outbound-replies"/>`のようにキュー指定を外しています。
- **ジョブリポジトリをポーリングする構成**: 応答チャネルで結果を受け取らないため、今回の取り違えとは経路が異なります。

### issue本文とdiffの差異

チャネル型の変更と、それが破壊的変更である点は、issueとdiffで一致しており、矛盾はありません。ただし、次の点に違いがあります。

- issueのコメントでは「`SubscribableChannel`を使用すると問題が解決する」とだけ説明されています。diffでは型の変更に加えて、相関IDによる振り分けも実装されています。
- このコメントで検証されたのは、[#4945](https://github.com/spring-projects/spring-batch/issues/4945#issuecomment-4616485052)（イベントが順不同で受信されるという、類似または関連する課題）で提供されたパッチです。今回のコミットと同一の内容かどうかは、入力情報からは確認できません。

## バグの発生タイミング

- **バグの発生したSpring Batchのバージョン**: issueに明記されていません。報告環境は、Spring Boot 2.5.6、Java 11、MySQL 8、Kafka 3です。
- **バグが発生したコミット**: issueとdiffからは特定できません。なお、[8c2d5a49f24b](https://github.com/spring-projects/spring-batch/commit/8c2d5a49f24b8a2b7bbddb9720068ef0c3a0136a)はバグを**修正した**コミットであり、混入元ではありません。
