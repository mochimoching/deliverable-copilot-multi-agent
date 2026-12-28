*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 12:00:33に生成されました）*

# v6.0向けH2マイグレーションスクリプトはジョブシーケンスの値をBATCH_JOB_INSTANCE_SEQに引き継ぐべき

**Issue番号**: #5698
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-12-03
**ラベル**: in: core, type: enhancement, related-to: ddl-scripts, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5698

## 内容

**バグの説明**

Spring Batch 6.0向けのH2マイグレーションスクリプトは、ジョブインスタンスのシーケンスを1から開始するように作成します。ID 1のジョブインスタンスが存在する5.2のデータベースでは、マイグレーション後に最初の新しいジョブインスタンスを作成すると、主キー重複エラー（SQLState 23505）が発生します。失敗した試行のたびにシーケンス値が1つ消費されるため、ジョブインスタンスが1からNまで存在する場合、最初のN回の作成が失敗します。このスクリプトは、[#4983](https://github.com/spring-projects/spring-batch/issues/4983) のために 2c30f147c で追加されました。スクリプトには `-- Copy last value from old sequence to new sequence` というコメントが含まれていますが、`DROP SEQUENCE BATCH_JOB_SEQ` の前にコピーを行うステートメントはありません。

**環境**

Spring Batch 5.2.6のH2スキーマ、6.1.0のマイグレーションスクリプト（6.0.0から変更なし）、H2 2.5.252（2.4.240でも同様）、Java 25。

**再現手順**

1. Spring Batch 5.2.6の `schema-h2.sql` スクリプトでH2データベースを初期化します。
2. 次のステートメントを実行します。

       INSERT INTO BATCH_JOB_INSTANCE (JOB_INSTANCE_ID, VERSION, JOB_NAME, JOB_KEY)
       VALUES (NEXT VALUE FOR BATCH_JOB_SEQ, 0, 'oldJob', 'a');

3. 6.1.0のcore jarに含まれる `org/springframework/batch/core/migration/6.0/migration-h2.sql` を適用します。
4. 次のステートメントを実行します。

       INSERT INTO BATCH_JOB_INSTANCE (JOB_INSTANCE_ID, VERSION, JOB_NAME, JOB_KEY)
       VALUES (NEXT VALUE FOR BATCH_JOB_INSTANCE_SEQ, 0, 'newJob', 'b');

   このINSERTは `Unique index or primary key violation: "PUBLIC.CONSTRAINT_3 PRIMARY KEY ON PUBLIC.BATCH_JOB_INSTANCE(JOB_INSTANCE_ID) ( /* key:1 */ ...)"` で失敗します。

**期待される動作**

INSERTがID 2で成功すること。現在のスクリプトは新しいシーケンスを1から開始するように作成するため、H2はINSERTを拒否します。

たとえばPostgreSQLのスクリプトは、シーケンスの名前を変更し、その値を保持します。シーケンスの名前を変更できないDB2 LUWについては、スクリプト内のコメントで、最後のシーケンス番号を新しいシーケンスに引き継ぐようユーザーに求めています（[#5166](https://github.com/spring-projects/spring-batch/issues/5166)）。H2もシーケンスの名前を変更できませんが、同じスクリプト内で、古いシーケンスの次の値から新しいシーケンスを開始できます。

**最小限の完全な再現可能な例**

上記の手順が完全な例です。プルリクエストでは、この修正がないと失敗するテストを `H2MigrationScriptIntegrationTests` に追加しています。


## コメント

### コメント 1 by beyondwin (2026-12-03)

PR: [#5699](https://github.com/spring-projects/spring-batch/issues/5699)

### コメント 2 by fmbenhassine (2026-12-03)

ご報告ありがとうございます！

> スクリプトには `-- Copy last value from old sequence to new sequence` というコメントが含まれていますが、`DROP SEQUENCE BATCH_JOB_SEQ` の前にコピーを行うステートメントはありません。

そのコメントは、ユーザーによる手動の作業を想定したもので、「TODO: ...」と書いておくべきでした。とはいえ、いずれにしても曖昧に読めるため、PR [#5699](https://github.com/spring-projects/spring-batch/issues/5699) を歓迎します。次のリリースに予定として組み込みます。
