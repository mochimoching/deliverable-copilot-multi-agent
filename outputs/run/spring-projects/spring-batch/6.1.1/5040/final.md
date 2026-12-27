*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:27:05に生成されました。*

# データベース関連の注意点とパフォーマンスのヒントやコツをまとめた付録を追加

## 課題概要

データベース固有の注意点とパフォーマンスのヒントを、Spring Batch のリファレンスドキュメントに付録としてまとめてほしい、というドキュメント改善の課題です。

発端は [Discussion [#5032](https://github.com/spring-projects/spring-batch/issues/5032)](https://github.com/spring-projects/spring-batch/discussions/5032) の投稿です。投稿者は PostgreSQL のデータを `JdbcCursorItemReader` で読むバッチでメモリ不足（OOM）に遭遇し、`DataSource` の `auto-commit` を無効にする必要があると突き止めるまでに多くの時間を費やしました。[リファレンスの該当ページ](https://docs.spring.io/spring-batch/reference/readers-and-writers/database.html)に注意書きがあれば助かった、というのが要望です。その後、MySQL や行ロックに関する注意点も挙がり、一般的なものと DB 固有のものを付録に集約する案になりました。

**用語の補足**

- **カーソルベースの読み込み**: クエリ結果に対するカーソルを進めながら、1行ずつ読み込む方式です。ただし、結果をどの単位でメモリに載せるかは JDBC ドライバーに左右されます。
- **サーバー側カーソル**: クエリ結果を DB 側に置いたまま、ドライバーが一定の行数ずつ取り寄せる方式です。これが使われないと、リーダーが1行ずつ読んでいても、ドライバーは先に全件をメモリに載せることがあります。
- **`auto-commit`**: SQL 文を1つ実行するごとに自動でコミットする、JDBC 接続の設定です。
- **フェッチサイズ**: DB から一度に取得する行数の目安として、JDBC ドライバーに渡す値です。解釈はドライバーによって異なります。
- **`verifyCursorPosition`**: `RowMapper` などの処理がカーソル位置を勝手に動かしていないかを、`JdbcCursorItemReader` が検証する設定です（既定は有効）。issue のコメントでは、1行ずつのストリーミング時は無効にする必要があるとされています。
- **`SELECT ... FOR UPDATE SKIP LOCKED`**: 選択した行をロックし、他のトランザクションがロック中の行は待たずに読み飛ばす SQL です。

**issue で挙がった注意点**

| DB | 起きること | issue で示された対処 |
|---|---|---|
| PostgreSQL（読み込み） | 結果セット全体がメモリに載り、OOM に至ることがある | `DataSource` の `auto-commit` を無効にする（例: `hikariDataSource.setAutoCommit(false)`） |
| PostgreSQL（行ロック） | リーダーが `SELECT ... FOR UPDATE SKIP LOCKED` で選択した行を更新しようとすると、ライターが固まる | 本文に対処の記載はなく、[Stack Overflow の回答](https://stackoverflow.com/questions/77358701/how-to-enable-itemwriter-to-write-items-to-database-when-rows-are-locked-by-item/77373190#77373190)を案内 |
| MySQL（読み込み） | 結果セット全体がメモリに載る | 方法1（1行ずつストリーミング）: `setFetchSize(Integer.MIN_VALUE)` と `setVerifyCursorPosition(false)` を呼び出す<br>方法2（カーソル）: JDBC URL に `useCursorFetch=true` を追加し、`setFetchSize(int)` で特定のサイズを指定する |
| MySQL（書き込み） | 既定の設定では `JdbcBatchItemWriter` の一括書き込みの性能を引き出せない（OOM とは別の話題） | JDBC URL に `rewriteBatchedStatements=true` を追加する。複数の INSERT などをまとめて送るようになり、コメントでは性能が大幅に向上するとされている |

MySQL の挙動は [Connector/J のドキュメント](https://dev.mysql.com/doc/connector-j/en/connector-j-reference-implementation-notes.html)の「ResultSet」セクション、最適化の詳細は[コメント投稿者の記事](https://tech.benelog.net/mysql-jdbc-batch-options)が参考として挙げられています。

PostgreSQL での読み込みの違いを図にすると、次のようになります。

```plantuml
@startuml
participant "JdbcCursorItemReader" as Reader
participant "PostgreSQL JDBCドライバー" as Driver
database "PostgreSQL" as DB

== auto-commit が有効な場合 ==
Reader -> Driver : クエリを実行
Driver -> DB : SQLを送信
DB --> Driver : 結果セット全体を返す
note over Driver : 全件をメモリに保持\n(大量データではOOMの恐れ)
loop 1行ずつ
  Reader -> Driver : 次の行を要求
  Driver --> Reader : メモリ上の行を返す
end

== auto-commit が無効で、フェッチサイズを指定した場合(サーバー側カーソル) ==
Reader -> Driver : クエリを実行
Driver -> DB : カーソルを使って問い合わせ
loop データがなくなるまで
  Driver -> DB : 続きの行を要求
  DB --> Driver : 一部の行を返す
  Driver --> Reader : 行を順に返す
end
@enduml
```

## 原因

- **技術的な原因**: PostgreSQL の JDBC ドライバーは、接続の `auto-commit` が無効になっていない限り、既定で結果セット全体をメモリに読み込みます。そのため、カーソルベースの `JdbcCursorItemReader` を使っていても、データ量が多いと OOM になりえます。
- **ドキュメント上の原因**: この DB 固有の挙動がリファレンスに書かれておらず、利用者が自力で原因を突き止める必要がありました。

いずれも JDBC ドライバーの仕様とドキュメント不足によるもので、Spring Batch 本体の不具合ではありません。

## 対応方針

**差分で確認できる変更**（[PR [#5426](https://github.com/spring-projects/spring-batch/issues/5426)](https://github.com/spring-projects/spring-batch/pull/5426)）

リファレンスの `database.adoc` にある `JdbcCursorItemReader` の説明に、PostgreSQL 向けの注意書き（NOTE）が追加されました。内容は次の3点です。

- `auto-commit` を無効にしない限り、PostgreSQL の JDBC ドライバーは既定で結果セット全体をメモリに読み込む
- サーバー側カーソルを有効にして大量データでの OOM を避けるには、`DataSource` の `auto-commit` を `false` にする（HikariCP での例: `spring.datasource.hikari.auto-commit=false`）
- 詳細は [PostgreSQL JDBC のドキュメント](https://jdbc.postgresql.org/documentation/query/#getting-results-based-on-a-cursor)を参照

**コメントで述べられている対応**（差分では確認できない内容）

- [#5420](https://github.com/spring-projects/spring-batch/issues/5420)、[#5096](https://github.com/spring-projects/spring-batch/issues/5096) と関連する改善コミットで解決した
- 上記の MySQL に関する記事の一部を付録に取り入れ、コミット [aa6fbcd](https://github.com/spring-projects/spring-batch/commit/aa6fbcd388dd43c5b6074ca2206e821747871b62) で執筆者をクレジットに記載した

**issue と差分の齟齬**

- issue は付録の追加を求めていますが、PR [#5426](https://github.com/spring-projects/spring-batch/issues/5426) の差分は既存ページへの NOTE 追加のみで、付録や MySQL、`SKIP LOCKED`、`rewriteBatchedStatements` の記述は含まれていません。別の PR やコミットで対応された可能性があります。
- 解決コメントの番号（[#5420](https://github.com/spring-projects/spring-batch/issues/5420)、[#5096](https://github.com/spring-projects/spring-batch/issues/5096)）と差分の PR 番号（[#5426](https://github.com/spring-projects/spring-batch/issues/5426)）が一致しません。[#5426](https://github.com/spring-projects/spring-batch/issues/5426) が「関連する改善」に当たる可能性はありますが、issue と PR [#5426](https://github.com/spring-projects/spring-batch/issues/5426) の差分からは判断できません。

**業務への影響**

- **共通**: 差分で確認できるのはドキュメントの変更だけなので、この変更を取り込んでも `JdbcCursorItemReader` の動作は変わらず、必要な設定は利用者側で行います。
- **PostgreSQL の場合**: 大量データを `JdbcCursorItemReader` で読むバッチがある場合は、使用する `DataSource` の `auto-commit` 設定を確認するとよいでしょう。あわせて、`JdbcCursorItemReader` の `setFetchSize(int)` に 0 より大きい値を指定しているかも確認してください。NOTE 本文にはありませんが、リンク先の PostgreSQL JDBC のドキュメントではフェッチサイズの指定も必要とされています。`DataSource` を独自に Bean 定義している場合、`spring.datasource.hikari.auto-commit` は反映されないことがあります。その場合は、issue の例のように Bean 定義の中で `hikariDataSource.setAutoCommit(false)` を呼ぶ方法があります。
- **MySQL の場合**: 大量データを `JdbcCursorItemReader` で読むバッチは、「課題概要」の表の方法1か方法2の設定が入っているか確認してください。`JdbcBatchItemWriter` で大量に書き込むバッチは、`rewriteBatchedStatements=true` の追加を検討してください。いずれも issue のコメントに基づく情報です。
