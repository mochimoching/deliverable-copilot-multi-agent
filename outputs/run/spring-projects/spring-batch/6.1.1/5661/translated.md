*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:05:07に生成されました）*

# KafkaItemWriterが失敗した送信のfutureを複数回の書き込みにわたって保持し続ける

**Issue番号**: #5661
**状態**: closed | **作成者**: COBI-98 | **作成日**: 2026-11-11
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5661

## 内容

**バグの説明**

`KafkaItemWriter`は、`KafkaTemplate`が返すfutureをインスタンスフィールドに収集し、各futureを待機した後、`flush()`の最後でそのリストをクリアします。その時点より前に何らかの例外がスローされると、リストはクリアされません。

- 送信のfutureの待機中に例外がスローされる、またはタイムアウトする
- `KafkaTemplate.flush()`が例外をスローする
- 同じチャンク内の先行する送信がfutureをリストに追加した後で、ある送信が同期的に例外をスローし、その結果`flush()`が一度も呼び出されない

同じライターインスタンスに対する次の`write()`は、自身のfutureを確認する前に、残っているfutureを確認します。以前の呼び出しで失敗したfutureがあると、新しい呼び出し自身の送信がすべて成功した場合でも、その呼び出しが失敗する可能性があります。また、後続の呼び出しがリストをクリアせずにfutureを追加することで、リストが増大し続ける可能性もあります。

フォールトトレラントなステップでは、書き込みの失敗後にチャンクをリトライしたり、個々のアイテムをスキャンしたりする際に、ライターを再利用します。失敗したfutureが残っていると、元の送信の問題が解消した後でもリトライ回数を使い果たしたり、本来は有効なアイテムがスキップとしてカウントされたりする可能性があります。

**環境**

Spring Batch `main`の`84bc35860`(6.1.0-SNAPSHOT)、Java 25.0.4.1、Spring Kafka 4.2.0-SNAPSHOT、Kafka client 4.4.0。同じクリーンアップのパターンは`v6.0.5`と`v5.2.4`にも存在します(ソースの比較のみ)。以下の単体テストには、データベースもKafkaブローカーも必要ありません。

**再現手順**

1. `KafkaItemWriter`を作成し、送信のfutureの1つが例外で完了するチャンクを指定して`write()`を呼び出します。この呼び出しは、想定どおり`ExecutionException`をスローします。
2. 同じインスタンスに対して、すべての送信が成功するチャンクを指定して`write()`を再度呼び出します。

2回目の呼び出しは、1回目の呼び出しで失敗した送信を原因とする`ExecutionException`をスローします。

また、アイテム数が6、チャンクサイズが3のチャンク指向ステップでも再現しました。

- **スキップ:** `skip(ExecutionException.class)`と`skipLimit(10)`を指定した場合、送信に失敗するのは`i3`だけです。他の5つのアイテムの送信は確認応答を受けているにもかかわらず、ステップは`read=6`、`write=0`、`skip=6`で完了します。
- **リトライ:** `retryLimit(3)`を指定した場合、`i2`の送信が1回失敗します。後続の送信は成功しますが、それでもステップは`write=0`で失敗します。

これらのカウントは、検証用に作成した簡易的な再現コードによるものです。Kafka 4.0.0のブローカーに対しても、トピックの`max.message.bytes`より大きいレコードを使用して、同じステップの結果を確認しました。ブローカーを使ったリトライのシナリオでは、リトライでレコードを正常に送信できるように、最初の失敗の後でその上限を引き上げました。

**期待される動作**

失敗した`write()`は、次の`write()`が確認することになるfutureを残すべきではありません。これらのシナリオでは、スキップのステップは`write=5`および`skip=1`で完了し、リトライのステップは`write=6`で完了するはずです。

非トランザクションの書き込みでは、失敗前にすでに送信されたレコードが、リトライまたはスキップのスキャン中に再度送信される可能性があります。そのような重複の防止は、この報告の対象外です。

**最小限の完全な再現可能な例**

以下のテストは、上記のリビジョンの既存の`KafkaItemWriterTests`に追加できます(`java.util.concurrent.ExecutionException`のインポートを追加してください)。このテストは2回目の`write()`で失敗します。

```java
@Test
void testWriteDoesNotRethrowPreviousAsyncFailure() throws Exception {
	when(this.kafkaTemplate.sendDefault("a", "a"))
		.thenReturn(CompletableFuture.failedFuture(new RuntimeException("send failed")));
	when(this.kafkaTemplate.sendDefault("b", "b")).thenReturn(CompletableFuture.completedFuture(null));

	assertThrows(ExecutionException.class, () -> this.writer.write(Chunk.of("a")));
	assertDoesNotThrow(() -> this.writer.write(Chunk.of("b")));
}
```

JDK 25を使用して、リポジトリのルートからテストを実行します。

```shell
./mvnw -nsu -pl spring-batch-infrastructure -Dtest=KafkaItemWriterTests#testWriteDoesNotRethrowPreviousAsyncFailure test
```

修正と回帰テストは用意できており、喜んでプルリクエストを提出します。
