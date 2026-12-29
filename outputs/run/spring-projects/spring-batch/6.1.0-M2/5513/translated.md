*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:43:32に生成されました）*

# JMSヘッダーに関するリモートチャンキングおよびリモートパーティショニングのサンプルのドキュメントが不正確

**Issue番号**: #5513
**状態**: closed | **作成者**: licenziato | **作成日**: 2026-09-01
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5513

## 内容

Spring Integration 7.1.xへのアップグレード後、リモートチャンキングおよびリモートパーティショニングの設定で処理が進まなくなります。マネージャーステップは、ワーカーノードからの応答を待ったまま無期限にハングします。

**バグの説明**
デバッグしたところ、ワーカーの応答メッセージはマネージャーのインバウンドチャネルに正常に到達しているものの、ステップ内部のAggregatorによって拒否または無視されています。受信メッセージのヘッダーに、フレームワークが生成した`correlationId`がありません。
これは、Spring Integration 7.1.1で導入された、より厳格なヘッダーマッピングのセキュリティポリシーが原因です。具体的には、ActiveMQ Artemisのような外部ブローカーで標準の`DefaultJmsHeaderMapper`を使用する場合、`correlationId`、`sequenceNumber`、`sequenceSize`といったSpring Integrationフレームワークのコアヘッダーは、プログラムによる設定で明示的にホワイトリストに登録しない限り、インバウンド/アウトバウンドの通過時にデフォルトで取り除かれます。

Spring Boot 4.1.1 / Spring Integrationにアップグレードすると、JMS経由のリモートパーティショニングが`java.lang.IllegalStateException: Null correlation not allowed`で失敗します。

`RemotePartitioningManagerStepBuilderFactory`は、`correlationId`ヘッダーが存在することを前提とするデフォルトの`HeaderAttributeCorrelationStrategy`を使用する応答アグリゲーターを自動的に構築します。

Spring Integrationは、内部の`correlationId`を`java.util.UUID`のようなプリミティブではない（NOT）ものとして設定します。JMSプロパティはプリミティブまたはStringでなければならないため、`DefaultJmsHeaderMapper`はシリアライズ時に`correlationId`を暗黙的に取り除きます。ワーカーが応答する際にはこのヘッダーが欠落しており、アグリゲーターがクラッシュします。

**環境**
- Spring Batch Integration 6.0.5
- Spring Integration 7.1.1

**再現手順**
1. `RemoteChunkingManagerBuilder`を使用して、標準的なリモートチャンキングまたはリモートパーティショニングのマネージャーを設定します。
2. デフォルトの`Jms.outboundAdapter()`を使用して、JMS（例: ActiveMQ Artemis）経由でメッセージを転送します。
3. Spring Integration 7.1.1の環境でバッチジョブを実行します。
4. ワーカーはチャンクを正常に処理して応答を送り返すものの、`correlationId`ヘッダーが失われているため、マネージャーの集約レイヤーがそれらを突き合わせることができないことを確認します。

**期待される動作**
提供されるカスタムの`HeaderMapper`によって`correlationId`が受け渡されること、または、処理がブロックされるこの状況を強調するようドキュメントが更新される必要があります。

 現時点で動作している私の設定では、カスタムの「すべて許可」ヘッダーマッパーを使用しています:  
```java    
  @Bean
    public DefaultJmsHeaderMapper batchJmsHeaderMapper() {
        return new DefaultJmsHeaderMapper("*");
    }
```

そして、これをすべてのアウトバウンドアダプターとインバウンドアダプターに組み込みます。例:
```java
Jms.messageDrivenChannelAdapter(connectionFactory)
                    .destination("artemis.batch.replies")
                    .headerMapper(batchJmsHeaderMapper))
```

**最小限の完全な再現可能サンプル**


## コメント

### コメント 1 by fmbenhassine (2026-09-10)

ご報告いただきありがとうございます。同じセキュリティ修正がSpring Integration 7.0.6にも適用されており、これはSpring Batch 6.0.5が使用しているバージョンです。適用していただいた変更は正しい対処方法であり、私たちのサンプルにも同様のコミットがあります（22aac374f2aadccabc20c0345579eb1fee6f7536 を参照）。

必要に応じてリファレンスドキュメントを更新し、v6.0.5のリリースノートにもアップグレードに関する注記を追加します。
