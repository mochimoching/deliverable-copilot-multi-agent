*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:58:03に生成されました）*

# KafkaItemReaderが、ポーリング済みでまだ返していないレコードのオフセットをコミットする

**Issue番号**: #5658
**状態**: closed | **作成者**: COBI-98 | **作成日**: 2026-11-09
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5658

## 内容

**バグの説明**

`KafkaItemReader`は、`poll()`が返したレコードをバッファリングし、`read()`から1件ずつ返します。`update()`では引数なしの`KafkaConsumer.commitSync()`を呼び出しており、これはポーリングによって進んだコンシューマーのポジションをコミットします。レコードがバッファに残っている間に更新が発生すると、コミット済みオフセットが、リーダーが返したレコードより先に進んでしまう可能性があります。これは、チャンクに含まれるレコード数が1回のポーリングで返されるレコード数より少ない場合に起こり得ます。

その後、ドキュメントに記載されているとおり`setPartitionOffsets(new HashMap<>())`によってKafkaのコミット済みグループオフセットから開始する実行では、バッファに残っていたそれらのレコードがスキップされます。これは`saveState=true`を指定した新しい`JobInstance`にも影響します。以前の`ExecutionContext`のチェックポイントが存在しないためです。保存済みの`ExecutionContext`のチェックポイントがある同じ`JobInstance`を再起動した場合は、私の再現環境では正しく再開されました。そのチェックポイントがKafkaのコミット済みオフセットより優先されるためです。

以下の再現手順では、`update()`によるコミットを切り分けるために、`enable.auto.commit=false`を明示的に設定しています。自動コミットを有効のままにすると、`close()`の間も含め、保存されているオフセットが独立して進む可能性があります。ただし、自動コミットを無効にするだけでは、この問題は防げません。

**環境**

Spring Batch `main`の`84bc35860`（6.1.0-SNAPSHOT）、Java 25.0.4.1、Kafkaブローカー 4.0.0（Testcontainers `apache/kafka:4.0.0`）、kafka-clients 4.4.0。同じ引数なしのコミット呼び出しは、`v6.0.5`と`v6.1.0-M1`にも存在します（ソースの比較のみ）。このリーダーレベルの再現にデータベースは必要ありません。

**再現手順**

1. 新規の単一パーティションのトピックを使用し、オフセット0から4までの5件のレコードを送信します。このトピックに対するコミット済みオフセットを持たないコンシューマーグループを使用します。
2. `enable.auto.commit=false`と`max.poll.records=5`を指定して`KafkaItemReader`を作成します。初期パーティションオフセットはデフォルト（0から開始）のままにします。リーダーをオープンし、2件のレコードを読み込み、残りのレコードがバッファリングされている間に`update()`を呼び出します。
3. リーダーをクローズし、コミット済みのグループオフセットを確認します。後続の実行への影響を確認するには、同じグループと空のパーティションオフセットのマップを指定して、新しいリーダーをオープンします。

コミット済みオフセットは2ではなく5になり、新しいリーダーはオフセット5から開始するため、`val2`、`val3`、`val4`がスキップされます。

**期待される動作**

ポーリング済みのレコードがバッファに残っている間、`update()`は、リーダーが返したレコードの次のオフセットのみをコミットする必要があります。この例ではオフセット2です。まだバッファに残っているレコードを越えてパーティションを進めるべきではありません。現在のセッションのポーリングで取得したすべてのレコードが返された後は、空のポーリングの後も含めて、後続の実行がコンシューマーのポジションから再開できるように、そのポジションの保持を引き続きサポートする必要があります。

**最小限の完全な再現可能サンプル**

以下のテストは、上記のリビジョンの既存の`KafkaItemReaderIntegrationTests`に追加できます。`setUpTopics()`に`new NewTopic("topic7", 1, (short) 1)`を追加し、`org.apache.kafka.clients.consumer.ConsumerConfig`のインポートを追加してください。このテストは、クラスの既存のKafkaコンテナ、プロデューサー、アサーションを再利用します。Dockerが必要です。

```java
@Test
void testUpdateCommitsOnlyReturnedRecords() throws Exception {
	for (int i = 0; i < 5; i++) {
		this.template.send("topic7", "val" + i).get();
	}
	Properties properties = new Properties();
	properties.putAll(this.consumerProperties);
	properties.setProperty(ConsumerConfig.ENABLE_AUTO_COMMIT_CONFIG, "false");
	properties.setProperty(ConsumerConfig.MAX_POLL_RECORDS_CONFIG, "5");
	this.reader = new KafkaItemReader<>(properties, "topic7", 0);
	this.reader.setPollTimeout(Duration.ofSeconds(1));
	this.reader.open(new ExecutionContext());
	assertThat(this.reader.read(), is("val0"));
	assertThat(this.reader.read(), is("val1"));
	this.reader.update(new ExecutionContext());
	this.reader.close();
	assertEquals(2, KafkaTestUtils.getCurrentOffset(kafka.getBootstrapServers(), "1", "topic7", 0).offset());
}
```

対応する部分的なポーリングのリグレッションテストは、変更を加えていないリビジョンで`expected: <2> but was: <5>`となり失敗しました。上記の例は、そのテストを短縮したものです。

統合テストはデフォルトの単体テストの実行から除外されているため、このテストは明示的に実行してください。

```shell
./mvnw -nsu -pl spring-batch-infrastructure -am test -Dtest=KafkaItemReaderIntegrationTests#testUpdateCommitsOnlyReturnedRecords -Dsurefire.failIfNoSpecifiedTests=false
```

修正は用意できています。この修正では、ポーリング済みのレコードがバッファに残っている間は、返されたレコードの次のオフセットのみをコミットします。ポーリング済みのすべてのレコードが返された後は、引き続きコンシューマーのポジションをコミットするため、レコードを1件も返さない実行でも、`auto.offset.reset=latest`の場合に開始ポジションが保持されます。また、自動コミットを無効にする必要があることもドキュメントに記載しています。喜んでPRを提出します。
