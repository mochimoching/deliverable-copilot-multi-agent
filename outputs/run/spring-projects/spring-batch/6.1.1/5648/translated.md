*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:49:56に生成されました）*

# リトライされたページクエリの後のリスタートが誤ったアイテムから再開される

**Issue番号**: #5648
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-11-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5648

## 内容

**バグの説明**

フォールトトレラントなチャンクステップが、失敗したページクエリをリトライしてそのチャンクをコミットした場合、リスタート時に誤ったアイテムから再開されます。その後、ジョブは行が二重に書き込まれた状態、またはまったく書き込まれていない状態で完了します。[Retry and `ItemReader`](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html#retryLogicAndReaders) のセクションには、ページングリーダーの位置はクエリが成功して初めて進むと記載されています。

`JdbcPagingItemReader`、ページサイズ4、10行という条件で、2ページ目のクエリが1回タイムアウトし、リトライが成功し、その後の書き込みが失敗する場合は次のようになります。

- チャンクサイズ4で、アイテム9の書き込みが失敗する場合: リスタートは6、7、8、9、10を書き込みます。アイテム6から8はすでにコミット済みでした。
- チャンクサイズ3で、アイテム7の書き込みが失敗する場合: リスタートは8、9、10を書き込みます。アイテム7は一度も書き込まれません。

これを6.0.6、6.1.0-RC1、mainで実際のデータベースに対して実行し、以下の条件でこれらの結果を得ました。

- MySQL 8.4と1つの`DataSource`: `max_execution_time`の超過(`UncategorizedSQLException`)または`lock_wait_timeout`の超過(`CannotAcquireLockException`)。
- PostgreSQL 16と、専用の`DataSource`を使用するリーダー: `statement_timeout`の超過(`QueryTimeoutException`)。

影響を受けない失敗もあります。PostgreSQLと1つの`DataSource`の場合、失敗したステートメントによってチャンクのトランザクションがアボートされます。専用の`DataSource`を使用するリーダーの強制終了されたコネクションは、チャンクのトランザクションにバインドされたままになるため、リトライも失敗します。どちらの場合も、ステップは正しいカウントで失敗し、そのリスタートは正しいアイテムから再開されます。

その他のリーダー:

- `RepositoryItemReader`(6.0.6、6.1.0-RC1)および`PageableItemReader`(6.1.0-RC1)、8行、チャンクサイズとページサイズが4の場合: 最初のページクエリが1回失敗し、アイテム5の書き込みが失敗します。リスタートは6、7、8を書き込み、アイテム5が欠けたまま完了します。`MongoPagingItemReader`はこのコードを共有していますが、共有のリスタートテストのモックでしか確認していません。これが発生するには、失敗してもチャンクのトランザクションがrollback-onlyとしてマークされないソースが必要です。ステップのトランザクションマネージャーを使用するSpring Data JPAリポジトリでは、ステップが`SilentlyRolledBackException`で失敗し、そのリスタートは正しく行われます。
- `JpaPagingItemReader`、[#5627](https://github.com/spring-projects/spring-batch/issues/5627) の修正(mainの`002cd7402`、`6.0.x`の`f929edcac`、未リリース)以降: 10行の場合、2ページ目のクエリが1回失敗し、アイテム9の書き込みが失敗します。リスタートはアイテム9が欠けたまま完了します。その修正より前は、リトライが`Resource-local transaction already active`で失敗していました。
- `JdbcPagingItemReader`、同じ修正以降、H2でチャンクサイズ4の場合: 最初のページクエリが1回失敗し、2ページ目がコミットされる前に次のチャンクが失敗すると、リスタートは`WHERE ((id > ?))`に対して`Parameter "[#1](https://github.com/spring-projects/spring-batch/issues/1)" is not set`で失敗します。その修正より前は、ジョブはアイテムなしで完了していました(#5627)。
- `maxItemCount`も失敗した試行をカウントします: mainで、`maxItemCount(4)`を指定し、ページクエリが1回失敗した場合、ジョブは3アイテムで完了します。

ここで扱わないもの: チャンクスキャンの前にスキップされた読み込みは、依然としてスキャンのオフセットにカウントされる(`ChunkOrientedStep`)ため、そのスキャンのリスタートでアイテムが失われる可能性があります。これは今回の変更の有無にかかわらず発生するもので、別途報告することができます。

**環境**

Spring Batch 6.0.6、6.1.0-RC1、main `84bc35860`(MySQL 8.4、PostgreSQL 16、H2)および`6.0.x` `19613797f`(H2)。Java 25。

**再現手順**

```java
new ChunkOrientedStepBuilder<Integer, Integer>(jobRepository, 3)
    .reader(new JdbcPagingItemReaderBuilder<Integer>().name("reader")
        .dataSource(dataSource) // MySQL, the DataSource of the transaction manager, max_execution_time=1000
        .selectClause("select id")
        .fromClause("from source_item")
        .sortKeys(Map.of("id", Order.ASCENDING))
        .rowMapper((rs, rowNum) -> rs.getInt(1))
        .pageSize(4)
        .build())
    .writer(writer) // fails once on item 7
    .transactionManager(transactionManager)
    .faultTolerant()
    .retryPolicy(RetryPolicy.builder()
        .maxRetries(1)
        .delay(Duration.ofMillis(2500))
        .includes(DataAccessException.class)
        .build())
    .build();
```

最初のチャンクの`afterCommit`コールバックで、別のセッションが`LOCK TABLES source_item WRITE`を実行し、コールバックはロックが取得されるまで待機します。そのセッションはロックを2秒間保持するため、2ページ目のクエリが1回`max_execution_time`を超過します。

ジョブを実行し、その後、失敗した実行をリスタートします。最初の実行ではアイテム1から6がコミットされ、`reader.read.count=7`となります。これは読み込まれたアイテム数より1つ多い値です。

**期待される動作**

リスタートは書き込まれなかった最初のアイテムから継続し、`read.count`には失敗したページクエリが含まれません。

**最小限の完全な再現可能な例**

プルリクエスト内の`ChunkOrientedStepPagingReaderRetryTests#restartAfterRetriedPageReadResumesWithTheFirstUnwrittenItem`です。このテストは、同じクラスの既存のテストと同様に行マッパーからページを失敗させるため、mainと`6.0.x`に適用できます。リリース版では、上記のステップのように失敗するステートメントが必要です。


## コメント

### コメント 1 by beyondwin (2026-11-05)

プルリクエスト: [#5649](https://github.com/spring-projects/spring-batch/issues/5649)
