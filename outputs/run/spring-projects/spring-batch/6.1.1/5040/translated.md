# データベース関連の注意点とパフォーマンスのヒントやコツをまとめた付録を追加

**Issue番号**: #5040
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2025-10-20
**ラベル**: in: documentation, type: enhancement, related-to: item-readers-writers
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5040

## 内容


### https://github.com/spring-projects/spring-batch/discussions/5032 で議論されました

<div type='discussions-op-text'>

<sup>**Sax388** による最初の投稿（2025年10月17日）</sup>
こんにちは。

バッチジョブがメモリ不足（OOM）エラーに陥る原因を突き止めるのに少し（あまりにも多くの）時間を費やしましたが、最終的に、`postgresql`ではデータソースの`auto-commit`を無効にする必要があることがわかりました（**結果セット全体がメモリ上に実体化されるのを防ぐためです**）。私の場合は、`hikariDataSource.setAutoCommit(false)`で解決しました。

```java
@Bean
@ConfigurationProperties("spring.datasource.revenue-message.configuration")
public HikariDataSource revenueMessagesDataSource(
  @Qualifier("revenueMessagesDataSourceProperties")
      DataSourceProperties revenueMessagesDataSourceProperties) {
  var hikariDataSource = revenueMessagesDataSourceProperties
          .initializeDataSourceBuilder()
          .type(HikariDataSource.class)
          .build();

  // To make use of JdbcCursorItemReader from Spring Batch, see https://jdbc.postgresql.org/documentation/query/#getting-results-based-on-a-cursor
  hikariDataSource.setAutoCommit(false);

  return hikariDataSource;
}
```

こちらのドキュメント https://docs.spring.io/spring-batch/reference/readers-and-writers/database.html を確認しましたが、この特異な挙動に触れた小さな注意書きの囲みがあれば、とてもありがたかったと思います <3。

よろしくお願いします 🙂 </div>

## コメント

### コメント 1 by fmbenhassine (2025-10-20)

同意しますし、共感できます。というのも、私も、フェッチサイズを`Integer.MIN_VALUE`に設定した場合にのみMySQLがデータをストリーミングすることを発見するまでに、同じくらいの時間と労力を費やした（そしてデバッグ中に髪の毛を何本か失った）からです。こちらの「ResultSet」セクションを参照してください: https://dev.mysql.com/doc/connector-j/en/connector-j-reference-implementation-notes.html

PostgreSQLに関する同様の注意点としてもう1つ、リーダーが`SELECT ... FOR UPDATE SKIP LOCKED`を使用して選択した行を更新しようとすると、アイテムライターが固まってしまうというものがあります。https://stackoverflow.com/questions/77358701/how-to-enable-itemwriter-to-write-items-to-database-when-rows-are-locked-by-item/77373190#77373190 を参照してください。

これらはDB固有の問題ではありますが、Spring Batchがドキュメントで注意を促すと非常に良いと思います。

### コメント 2 by benelog (2025-11-28)



上記で部分的に言及されているとおり、MySQLの使用時にResultSet全体がメモリに読み込まれるのを防ぐには、主に2つの方法があります。

1.  **結果を1行ずつストリーミングする**
    * `JdbcCursorItemReader.setFetchSize(Integer.MIN_VALUE)`を呼び出します。
    *  `JdbcCursorItemReader.setVerifyCursorPosition(false)`も呼び出す必要があります。
2. **カーソルベース**
    * JDBC URLのプロパティに`useCursorFetch=true`を追加します。
    * 特定のフェッチサイズを指定して`JdbcCursorItemReader.setFetchSize(int)`を呼び出します。

さらに、ドキュメントにDBMS固有のヒントを含めることを目指すのであれば、MySQLで`JdbcBatchItemWriter`を使用する際に、JDBC URLに`rewriteBatchedStatements=true`を追加するとパフォーマンスが大幅に向上することにも言及すると有益でしょう。他の開発者の方々も、このドキュメントがSpring Batchに必要だと同意されるのであれば、`JdbcBatchItemWriter`専用の課題を別途作成できます。

参考までに、Spring BatchをMySQLで使用する際の最適化に役立つ、より詳細な情報を次のURLにまとめています: https://gist.github.com/benelog/e7560ccf29c4365d939e9c3d210f9086


### コメント 3 by fmbenhassine (2025-12-04)

@benelog 素晴らしい記事ですね！共有していただきありがとうございます🙏

これらのパフォーマンスのヒントやコツ（一般的なものとDB固有のもの）をすべて、リファレンスドキュメントの一部として付録にまとめるのが良いと思います。

### コメント 4 by benelog (2026-10-02)

上記の私のコメントでリンクした記事は https://tech.benelog.net/mysql-jdbc-batch-options に移動しました。今後はそちらでメンテナンスされます。

### コメント 5 by fmbenhassine (2026-12-09)

#5420、#5096 および関連する改善コミットで解決しました。PRを提供してくださった @helloJosh と @won-seoop に感謝します。

@benelog 記事を共有していただき、改めてありがとうございます。その一部を付録に取り入れ、aa6fbcd388dd43c5b6074ca2206e821747871b62 であなたをクレジットに記載しました。
