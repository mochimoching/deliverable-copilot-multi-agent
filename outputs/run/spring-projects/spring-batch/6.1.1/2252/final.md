*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日 20:10:45に生成されました。*

# ジョブリポジトリの SERIALIZABLE 分離レベルに対する Oracle の要件をドキュメント化する

## 課題概要

Oracle をジョブリポジトリ（メタデータテーブル）の DB として使い、`SERIALIZABLE` 分離レベルでトランザクションを実行する場合に `INITRANS` の設定が必要になりますが、ドキュメントに書かれていません。対象は [#2252](https://github.com/spring-projects/spring-batch/issues/2252)（元は Jira の BATCH-1328、影響バージョン 2.0.1）です。

**`INITRANS` とは**: Oracle のテーブル／インデックスのパラメータで、同じデータブロックを同時に更新できるトランザクションの数の初期枠です。足りないと待ちやエラーが起きることがあります。

**`SERIALIZABLE` との関係**: `AbstractJobRepositoryFactoryBean` が作成する `SimpleJobRepository` の既定の分離レベルは `SERIALIZABLE` です。この分離レベルのトランザクションは、同じブロックで同時に処理が重なると枠を使い切りやすく、報告者が参照したフォーラム投稿では `INITRANS` が少なくとも 3 必要とされています（根拠は投稿のリンク先にあり、この issue 内では検証されていません）。

業務への影響として、ジョブを短い間隔で続けて実行すると、`SyncTaskExecutor` を使っていても例外が出る可能性が報告されています。具体的なエラー内容は issue に書かれていません。

どのテーブルに設定すべきかは、議論でも特定できませんでした。`BATCH_JOB_INSTANCE` など複数のテーブルが候補に挙がっています。

## バグの発生タイミング

Oracle をメタデータテーブルの DB に使い、`SERIALIZABLE` 分離レベルで、ジョブを続けて実行する（同じブロックへの更新が重なる）場合に問題が出る可能性があります。

## 原因

サンプル DDL は最小限の構成で、インデックスや `INITRANS` のような DBA 向けのチューニングは含みません。Oracle で `SERIALIZABLE` を使う場合に必要な設定も、これまでドキュメントに書かれていませんでした。

## 対応方針

サンプル DDL は変更せず、ドキュメントの推奨事項として追記する方針になり、「ドキュメント改善」として扱われました。既存のメタデータテーブルのインデックス推奨の記載（[Meta-Data Schema](https://docs.spring.io/spring-batch/4.1.x/reference/html/schema-appendix.html#recommendationsForIndexingMetaDataTables)、4.1.x 版のため、お使いの版のドキュメントも確認してください）への追記が想定されていました。

PR（[#5610](https://github.com/spring-projects/spring-batch/pull/5610)）は `spring-batch-docs/modules/ROOT/pages/schema-appendix.adoc` のインデックス推奨表の直後に `[NOTE]` を追加するだけで、コードやサンプル DDL（`schema-oracle*.sql`）は変更せず、実行時の挙動は変わりません。

Oracle で `SERIALIZABLE` を使う場合は、次の点を確認してください。

- 自分の環境で、メタデータテーブルの `INITRANS` が 3 以上か確認する。書き込みが集中する場合は、さらに大きくする。
- サンプル DDL は `INITRANS` を設定していないため、そのまま本番に使わず、ワークロードに応じて DBA と相談してカスタマイズする。

注記は「3 以上が必要」としており、Oracle のドキュメントへのリンクが付いています（[リンク](https://docs.oracle.com/en/database/oracle/oracle-database/19/adfns/sql-processing-for-application-developers.html#GUID-E79D04D4-6543-49B3-BAEB-D6585EE67AD7)）。

次の点は、PR で変わっていません。

- issue では特定のテーブルが議論されましたが、PR の注記は「メタデータテーブル」と総称しており、特定のテーブルを指定していません。
- 注記は Oracle のドキュメントへのリンクのみで、推奨 DDL は示されていません。
