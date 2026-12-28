## 課題概要

Spring Batch 5.2 の H2 データベースを、6.0 向けマイグレーションスクリプト `migration-h2.sql` で移行すると、移行後の新しいジョブインスタンスの作成が主キー重複エラー（SQLState 23505）で失敗する、という課題です（[#5698](https://github.com/spring-projects/spring-batch/issues/5698)）。

影響を受けるのは、**H2 に既存のジョブインスタンスを残したまま、このスクリプトで 5.2 から移行する場合**です。

**前提知識の補足**

- **ジョブインスタンスの ID 採番**: `BATCH_JOB_INSTANCE` は、ジョブ名とジョブパラメータで識別されるジョブインスタンスを記録するテーブルです。主キーの `JOB_INSTANCE_ID` には、データベースのシーケンスから取得した値が入ります。
- **シーケンス名の変更**: 採番用のシーケンスは、5.2 では `BATCH_JOB_SEQ`、6.0 では `BATCH_JOB_INSTANCE_SEQ` です。`migration-h2.sql` は、既存のデータベースをこの新しい名前に合わせるためのスクリプトです。

**何が起きるか**

修正前のスクリプトでは、新しいシーケンスが 1 から始まるため、既存の ID と衝突します。

```plantuml
@startuml
title 修正前のスクリプトで移行した場合
actor 利用者
participant "BATCH_JOB_SEQ\n(旧シーケンス)" as OldSeq
participant "BATCH_JOB_INSTANCE_SEQ\n(新シーケンス)" as NewSeq
database "BATCH_JOB_INSTANCE" as Table

== 移行前 (5.2) ==
利用者 -> OldSeq : 次の値を取得
OldSeq --> 利用者 : 1
利用者 -> Table : INSERT (ID = 1, oldJob)
Table --> 利用者 : 成功

== migration-h2.sql を適用 ==
利用者 -> NewSeq ** : CREATE SEQUENCE (1 から開始)
利用者 -> OldSeq !! : DROP SEQUENCE

== 移行後 ==
利用者 -> NewSeq : 次の値を取得
NewSeq --> 利用者 : 1
利用者 -> Table : INSERT (ID = 1, newJob)
Table --> 利用者 : 主キー重複エラー (23505)
@enduml
```

失敗した場合もシーケンスの値は 1 つ消費されます。そのため、ID が 1 から N まで存在するデータベースでは、移行後の最初の N 回の作成が失敗します。

報告時の環境は、Spring Batch 5.2.6 の H2 スキーマ、6.1.0 のマイグレーションスクリプト、H2 2.5.252（2.4.240 でも同様）、Java 25 です。

## 原因

修正前の `migration-h2.sql` は、開始値を指定せずに `BATCH_JOB_INSTANCE_SEQ` を作成し、値を引き継がないまま `BATCH_JOB_SEQ` を削除していました。

```sql
CREATE SEQUENCE BATCH_JOB_INSTANCE_SEQ;
-- Copy last value from old sequence to new sequence
DROP SEQUENCE BATCH_JOB_SEQ;
```

H2 はシーケンス名の変更をサポートしていないため、「新規作成して旧シーケンスを削除する」方式が採られています。この方式では値の引き継ぎが別途必要ですが、スクリプトには「最後の値をコピーする」というコメントがあるだけで、対応するステートメントがありませんでした。

メンテナーによると、このコメントはユーザーによる手動の作業を想定したもので、「TODO: ...」と書いておくべきだったとのことです。曖昧に読めることも認めたうえで、修正の PR を歓迎しています。

## 対応方針

PR [#5699](https://github.com/spring-projects/spring-batch/issues/5699) で、`migration-h2.sql` が旧シーケンスの次の値から新シーケンスを開始するように修正されました。マイルストーンは 6.1.1 です。

```sql
-- Start the new sequence with the next value of the old sequence
CREATE SEQUENCE BATCH_JOB_INSTANCE_SEQ START WITH (NEXT VALUE FOR BATCH_JOB_SEQ);
DROP SEQUENCE BATCH_JOB_SEQ;
```

コメントも実際の処理に合わせて書き換えられており、このスクリプトを使えば、値を引き継ぐための手動作業は不要になります。変更されたのはスクリプトとテストで、Java の本体コードに変更はありません。

| 項目（ID 1 が登録済みの場合） | 修正前 | 修正後 |
|---|---|---|
| 新シーケンスの開始値 | 1 | 2（旧シーケンスの次の値） |
| 移行後最初の INSERT | 主キー重複エラー | ID 2 で成功 |

**追加されたテスト**

`H2MigrationScriptIntegrationTests` に `migrationShouldPreserveTheNextJobInstanceId` が追加されました。5.2 のスキーマにジョブインスタンスを 1 件登録し、さらにシーケンスの値を 1 つ消費して欠番を作ってから移行します。その後、`createJobInstance` で作成したジョブインスタンスの ID が 3 になることを確認します。

**issue 本文と diff の整合性**

修正方針は一致しており、齟齬は見当たりません。期待される ID は issue の再現手順では 2、テストでは 3 ですが、これはテストが意図的に欠番を作っているためで、矛盾ではありません。

**他のデータベースとの違い（issue 本文による）**

| データベース | シーケンス値の引き継ぎ方法 |
|---|---|
| PostgreSQL | シーケンスの名前を変更し、値を保持する |
| DB2 LUW | 名前を変更できないため、最後の番号を引き継ぐようスクリプト内のコメントでユーザーに求める（[#5166](https://github.com/spring-projects/spring-batch/issues/5166)） |
| H2（修正後） | 名前を変更できないため、旧シーケンスの次の値から新シーケンスを開始する |

なお、この issue には `for: backport-to-6.0.x` ラベルが付いていますが、6.0.x へのバックポートが実施されたかどうかは、入力情報からは確認できません。

## バグの発生タイミング

ラベルは `type: enhancement` ですが、主キー重複エラーの再現手順が示されているため、内容からバグと判断しました。

- **発生バージョン**: 6.0.0 で提供されたスクリプトから存在し、6.1.0 でも同じ内容です。
- **発生コミット**: [2c30f147c](https://github.com/spring-projects/spring-batch/commit/2c30f147c)（[#4983](https://github.com/spring-projects/spring-batch/issues/4983) への対応でスクリプトを追加）
