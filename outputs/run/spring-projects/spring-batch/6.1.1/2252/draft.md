## 課題概要

Oracle をジョブリポジトリ（メタデータテーブル）の DB として使い、`SERIALIZABLE` 分離レベルでトランザクションを実行する場合の `INITRANS` 要件が、ドキュメントに記載されていないという課題です（[#2252](https://github.com/spring-projects/spring-batch/issues/2252)、元は Jira の BATCH-1328、影響バージョン 2.0.1）。

**`INITRANS` とは**: Oracle のテーブル／インデックスのパラメータで、各データブロックにあらかじめ確保するトランザクションエントリ（同一ブロックを同時に更新するトランザクションの管理枠）の数です。

**`SERIALIZABLE` との関係**: `AbstractJobRepositoryFactoryBean` が作成する `SimpleJobRepository` の既定の分離レベルは `SERIALIZABLE` です。報告者が参照したフォーラム投稿によると、この分離レベルのトランザクションには `INITRANS` が少なくとも 3 必要とされています（根拠は元投稿のリンク先で、この issue 内では検証されていません）。

業務上の影響として、報告者は、ジョブを立て続けに実行すると、`SyncTaskExecutor` を使っていても例外が発生しうると述べています。具体的な例外メッセージは入力に記載がありません。

議論に出たテーブルと論点は次のとおりです。

| テーブル | 議論の内容 |
|---|---|
| `BATCH_JOB_EXECUTION` | Dave Syer が `INITRANS` 設定の対象として挙げた |
| `BATCH_JOB_INSTANCE` | Ian Brandt が、同じ `SERIALIZABLE` トランザクション内で挿入されるため必要と指摘 |
| `BATCH_JOB_PARAMS` | Dave Syer が、再起動以外では通常挿入が行われると指摘 |
| `BATCH_JOB_EXECUTION_CONTEXT` | Dave Syer が、場合によって挿入が行われると指摘 |

どのテーブルに設定すべきかについて、issue 内で結論は出ていません。

## 原因

提供されているサンプル DDL は出発点であり、インデックスや DBA 向けの設定といった最適化を意図的に含めていません（Dave Syer、Mahmoud Ben Hassine のコメント）。そのため `INITRANS` も未設定で、かつ Oracle での `SERIALIZABLE` 利用時に必要となる設定がドキュメントにも書かれていませんでした。

## 対応方針

issue のやり取りでは、サンプル DDL を変更するのではなく、ドキュメントでの推奨事項として追記する方向になり、Mahmoud Ben Hassine が「ドキュメント改善」として扱うことにしました。リファレンスの [Meta-Data Schema](https://docs.spring.io/spring-batch/4.1.x/reference/html/schema-appendix.html#recommendationsForIndexingMetaDataTables) セクションにすでにインデックス推奨が載っており、そこへの追記が想定されています。

diff（[PR #5610](https://github.com/spring-projects/spring-batch/pull/5610)）の内容:

- 変更ファイルは `spring-batch-docs/modules/ROOT/pages/schema-appendix.adoc` の 1 つのみ
- メタデータテーブルのインデックス推奨表の直後に `[NOTE]` ブロックを追加
- 注記の内容:
  - Oracle で `SERIALIZABLE` トランザクションを使う場合、メタデータテーブルの `INITRANS` 設定を DBA と相談して確認する
  - Oracle は、この分離レベルで `3` 以上を要求し、同じブロックを更新するトランザクションが多い場合はより大きい値を推奨する
  - サンプルの Oracle DDL は `INITRANS` を設定していないため、ワークロードに応じたカスタマイズが必要になりうる
  - [Oracle のドキュメント](https://docs.oracle.com/en/database/oracle/oracle-database/19/adfns/sql-processing-for-application-developers.html#GUID-E79D04D4-6543-49B3-BAEB-D6585EE67AD7)へのリンクを掲載
- コードやサンプル DDL（`schema-oracle*.sql`）は変更しておらず、実行時の挙動は変わりません

業務への影響は、Oracle と `SERIALIZABLE` の組み合わせで運用している場合、自前の DDL で `INITRANS` を確認する根拠がドキュメントで得られる点です。

### issue 本文と diff の齟齬

- 報告者は当初サンプルスクリプトへの `INITRANS` 設定を提案していたが、実際の対応はドキュメント注記のみで、DDL は変更されていない（議論の方向とは整合）。
- 対象テーブルは issue では `BATCH_JOB_EXECUTION` / `BATCH_JOB_INSTANCE` などで議論が分かれていたが、diff は「メタデータテーブル」と総称しており、特定のテーブルを指定していない。
- コメント 5 で求められた「Oracle の推奨スクリプト」そのものは diff に含まれず、Oracle ドキュメントへのリンクのみ。これが質問への回答として意図されたかは入力からは不明。
