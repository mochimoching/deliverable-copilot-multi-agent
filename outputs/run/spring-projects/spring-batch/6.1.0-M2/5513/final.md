*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:45:37に生成されました。*

# JMSヘッダーに関するリモートチャンキングおよびリモートパーティショニングのサンプルのドキュメントが不正確

## 課題概要

Spring Integrationを更新すると、JMS経由のリモートチャンキング／リモートパーティショニングで、マネージャーステップがワーカーの応答を待ったままハングする、または`IllegalStateException: Null correlation not allowed`で失敗することがある、という報告です（[#5513](https://github.com/spring-projects/spring-batch/issues/5513)）。リファレンスドキュメントの設定例に必要なヘッダー設定が抜けていたため、ドキュメントのバグとして扱われました。

障害調査で見誤りやすいのは、**ワーカーの処理は成功し、応答メッセージもマネージャーのインバウンドチャネルまで届いている**点です。問題は、届いた応答に`correlationId`ヘッダーがなく、マネージャーが応答を突き合わせられないことにあります。

### 用語の補足

| 用語 | 説明 |
|---|---|
| `correlationId` / `sequenceNumber` / `sequenceSize` | Spring Integrationのメッセージヘッダー。順に、関連するメッセージをまとめるためのID、グループ内の順番、グループの総数を表します。 |
| アグリゲーター | 複数のメッセージを1つに集約する部品。リモートパーティショニングでは`RemotePartitioningManagerStepBuilderFactory`が応答用のものを自動構築し、既定の`HeaderAttributeCorrelationStrategy`が`correlationId`ヘッダーを使って応答を突き合わせます。 |
| `DefaultJmsHeaderMapper` | JMSメッセージのプロパティと、Spring Integrationのメッセージヘッダーを相互に変換するクラスです。受信時は、許可リスト（`propertyNames`）に一致するJMSプロパティだけをメッセージヘッダーに戻します。許可リストはコンストラクターの引数で指定します。 |

### 処理の流れ

修正後のドキュメントの説明に基づき、応答の受信時にヘッダーが落ちる流れを示します。

```plantuml
@startuml
participant "マネージャーステップ" as M
queue "JMSブローカー" as B
participant "ワーカー" as W
participant "DefaultJmsHeaderMapper\n(マネージャーの受信側)" as H
participant "アグリゲーター" as A

M -> B : リクエストを送信
B -> W : リクエストを配信
W -> W : 処理は成功
W -> B : 応答を送信
B -> H : 応答を配信
H -> H : 許可リストにない\ncorrelationId 等を破棄（通知なし）
H -> A : correlationId のない応答
A -> A : 応答を突き合わせられない
note over M, A
応答待ちのままハング、または
IllegalStateException: Null correlation not allowed
end note
@enduml
```

### 業務への影響

対象となるのは、Spring Integration 7.0.6以降（Spring Batch 6.0.5が使用するバージョンを含む）に上げ、JMS（ActiveMQ Artemisなど）でリモートチャンキング／リモートパーティショニングを使っている場合です。6.0.x系のパッチ更新でも影響を受ける可能性があります。該当する場合は、次の手順で確認してください。

1. マネージャーの応答受信側とワーカーのリクエスト受信側で、受信アダプター（`Jms.messageDrivenChannelAdapter`）を探します。修正後のドキュメントのNOTEが必須としているのは応答の受信側で、リクエストの受信側はコード例に基づきます。
2. `.headerMapper(...)`がなければ、「設定方法の選択肢」のどちらかを設定します。
3. テスト環境で応答の`correlationId`が維持され、マネージャーステップが完了することを確認します。

今回の修正はドキュメントのみなので、Spring Batchを更新しても既存の設定は自動では直りません。

## 原因

- **直接の原因**: Spring Integrationのセキュリティ修正でヘッダーマッピングが厳格になり、修正後のドキュメントによると、7.0.6以降は既定で`content_type`しかマッピングされなくなりました。そのため、`headerMapper`を指定していない設定では、`correlationId`などが通知なく取り除かれます。
- **ドキュメント側の問題**: `scalability.adoc`と`externalizing-execution.adoc`の受信フローの設定例に`headerMapper`の指定がなく、例のとおりに設定すると必要なヘッダーが失われる状態でした。

## 対応方針

[コミット 980f8ccd7a43](https://github.com/spring-projects/spring-batch/commit/980f8ccd7a4371108a890c1ee9204cdac7370b2e)で、リファレンスドキュメントのみが修正されました。Spring Batch本体のJavaコードの変更は含まれていません。

### ドキュメントの変更内容

- **注意書き（NOTE）の新設**: `externalizing-execution.adoc`のリモートチャンキング／リモートパーティショニングの説明の冒頭に追加されました。JMSで応答を受信する受信アダプターでは、Spring Batchが必要とする3つのヘッダーをマッピングするよう求め、設定しない場合の症状も説明しています。
- **コード例5か所の修正**: 受信アダプターに`.headerMapper(new DefaultJmsHeaderMapper("*"))`を追加しました。
  - `scalability.adoc`: `requests`の受信フロー（1か所）
  - `externalizing-execution.adoc`: `replies`、`requests`、`stagingQueue`、`requestsQueue`の受信フロー（4か所）

修正後の設定例（`replies`の受信フロー）は次のとおりです。

```java
return IntegrationFlow
        .from(Jms.messageDrivenChannelAdapter(connectionFactory)
                .headerMapper(new DefaultJmsHeaderMapper("*"))
                .destination("replies"))
        .channel(replies())
        .get();
```

### 設定方法の選択肢

| 設定 | マッピング対象 | 向いているケース |
|---|---|---|
| `new DefaultJmsHeaderMapper("*")` | すべてのJMSプロパティ | 簡潔に設定したい場合。ただし許可範囲は広くなります。 |
| `new DefaultJmsHeaderMapper("correlationId", "sequenceNumber", "sequenceSize")` | Spring Batchが必要とする3ヘッダーのみ | セキュリティ要件上、すべて許可するのが緩すぎる場合 |

2つ目の設定では、独自のJMSプロパティは許可リストに含まれません。業務で使っているものがあれば、追加が必要になると考えられます。

### issue本文とdiffの齟齬

| 観点 | issue本文 | diff（修正後のドキュメント） |
|---|---|---|
| 挙動が変わったバージョン | Spring Integration 7.1.1 | 7.0.6以降（コメントでも、同じセキュリティ修正が7.0.6に適用されていると説明） |
| ヘッダーが落ちる箇所 | 受信アダプター／送信アダプターの両方。JMSプロパティに設定できるのはプリミティブ型かStringなどに限られるため、`UUID`などの値を持つ`correlationId`はシリアライズ時に落ちるとも説明 | 受信アダプター。許可リストに一致しないため、メッセージヘッダーに戻されないと説明 |
| 設定箇所 | すべての送信アダプター／受信アダプター | 受信アダプターのみ |

修正後のドキュメントが設定を求めているのは受信側です。送信側の設定が不要かどうかは明記されていません。自分の環境で`correlationId`が往復で維持されるかを確認してください。なお、NOTEの対象は応答の受信アダプターですが、コード例ではリクエストなどの受信アダプターにも設定を追加しています。

### メンテナーのコメント

メンテナーは、報告者の対処（`DefaultJmsHeaderMapper("*")`の設定）を正しい方法と認め、サンプルにも同様のコミット（[22aac374f2aa](https://github.com/spring-projects/spring-batch/commit/22aac374f2aadccabc20c0345579eb1fee6f7536)）があると述べています。また、v6.0.5のリリースノートにアップグレードに関する注記を追加する予定としていますが、追記の完了は入力情報からは確認できません。

## バグの発生タイミング

- **バグが報告されたSpring Batchのバージョン**: Spring Batch Integration 6.0.5（Spring Integration 7.1.1との組み合わせ）
  - コメントによると、Spring Batch 6.0.5が使用するSpring Integration 7.0.6にも同じセキュリティ修正が適用されています。
  - 6.0.4以前への影響は、入力情報からは分かりません。
- **バグが発生したコミット**: 入力情報からは特定できません。きっかけはSpring Integration側のセキュリティ修正と説明されていますが、該当コミットへのリンクは記載されていません。
- **参考（修正コミット）**: [980f8ccd7a43](https://github.com/spring-projects/spring-batch/commit/980f8ccd7a4371108a890c1ee9204cdac7370b2e)（マイルストーン: 6.1.0-M2）。`for: backport-to-6.0.x`ラベルが付いていますが、バックポートの完了は確認できません。
