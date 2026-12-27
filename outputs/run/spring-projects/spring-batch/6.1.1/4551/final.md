*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:44:58に生成されました。*

# メタデータテーブルのインデックス作成に関する推奨事項を改善

## 課題概要

Spring Batch のリファレンスにある [_Recommendations for Indexing Metadata Tables_](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables)（メタデータテーブルのインデックス作成に関する推奨事項）に、**外部キーの観点が抜けている**という指摘です。機能の不具合ではなく、ドキュメントの改善要望にあたります。

**メタデータテーブルとは**: ジョブやステップの実行状態を保存する、`BATCH_JOB_INSTANCE` や `BATCH_STEP_EXECUTION` などのテーブルです。ジョブの起動時やリスタート時、ステップの実行前などに検索されます。

従来の推奨事項は、SQL の `WHERE` 句で使われるカラムだけを扱っていました。起票者は、外部キーのインデックスは結合を含むクエリの高速化に重要なので、これも考慮すべきだと提案しています。

**外部キーとインデックスの関係**: 外部キー制約を定義しても、参照元のカラムにインデックスが自動で作成されるとは限りません。インデックスがないと、たとえば `JOB_EXECUTION_ID` で `BATCH_STEP_EXECUTION` を結合・検索するときにテーブル全体を走査することがあり、データが増えるほど遅くなりやすくなります。たとえば PostgreSQL では、インデックスのない外部キーを [wiki で紹介されている方法](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys)で検出できます。

次の図は、更新後の推奨事項の表に登場するテーブルと、検索・結合に使われるカラムのつながりを示したものです（全カラムは記載していません）。

```plantuml
@startuml
hide circle
hide methods

entity "BATCH_JOB_INSTANCE" as JI {
  JOB_INSTANCE_ID
  JOB_NAME
  JOB_KEY
}
entity "BATCH_JOB_EXECUTION" as JE {
  JOB_EXECUTION_ID
  JOB_INSTANCE_ID
}
entity "BATCH_JOB_EXECUTION_PARAMS" as JP {
  JOB_EXECUTION_ID
}
entity "BATCH_STEP_EXECUTION" as SE {
  JOB_EXECUTION_ID
  STEP_NAME
}

JI -- JE : JOB_INSTANCE_ID
JE -- JP : JOB_EXECUTION_ID
JE -- SE : JOB_EXECUTION_ID
@enduml
```

## 原因

既存のガイダンスが `WHERE` 句のカラムだけに焦点を当てており、結合で使われる外部キーカラムに触れていなかったためです。

これとは別に、`WHERE` 句の表も更新が必要な状態でした。コメントによると、現在のバージョンのクエリに合わせる更新が [#5549](https://github.com/spring-projects/spring-batch/issues/5549) で行われています。

## 対応方針

リファレンスの該当セクションが改善されました。以下では、コメントに基づく全体像と、diff で確認できる変更を分けて説明します。

### 全体像（コメントに基づく情報）

メンテナーのコメントによると、[更新後のセクション](https://docs.spring.io/spring-batch/reference/6.1-SNAPSHOT/schema-appendix.html#recommendationsForIndexingMetaDataTables)は次の2つのサブセクションで構成されています。

| サブセクション | 内容 |
|---|---|
| `WHERE` 句で使用されるカラム | 既存の表を、現在のバージョンのクエリに合わせて更新したもの（[#5549](https://github.com/spring-projects/spring-batch/issues/5549)） |
| 外部キーカラム（新規） | インデックスの候補となる外部キーカラム、Spring Batch が提供する DDL スクリプトではそれらに自動でインデックスが作成されないデータベース、PostgreSQL 向けの例、[Unindexed foreign keys](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys) クエリへのリンク |

### diff で確認できる変更

提供された diff（[PR [#5550](https://github.com/spring-projects/spring-batch/issues/5550)](https://github.com/spring-projects/spring-batch/pull/5550)）の変更対象は `schema-appendix.adoc` のみで、`WHERE` 句の表が次のように更新されています。

| 対象テーブル | 変更前の条件 | 変更後の条件 | 変更後に記載された実行頻度 |
|---|---|---|---|
| `BATCH_JOB_INSTANCE` | `JOB_NAME = ? and JOB_KEY = ?` | 変更なし | ジョブの起動ごと（変更なし） |
| `BATCH_JOB_EXECUTION` | `JOB_INSTANCE_ID = ?` | 変更なし | 既存のジョブインスタンスに対する起動ごと（リスタートなど） |
| `BATCH_JOB_EXECUTION_PARAMS` | 記載なし | `JOB_EXECUTION_ID = ?` | ジョブ実行の読み込みごと（リスタート時の、ジョブインスタンスの各実行など） |
| `BATCH_STEP_EXECUTION` | `VERSION = ?` | 削除 | － |
| `BATCH_STEP_EXECUTION` | 記載なし | `JOB_EXECUTION_ID = ?` | ジョブ実行を読み込み、そのステップ実行を紐付けるとき |
| `BATCH_JOB_EXECUTION` と `BATCH_STEP_EXECUTION` の結合 | `STEP_NAME = ? and JOB_EXECUTION_ID = ?`（`BATCH_STEP_EXECUTION` 単独） | `JE.JOB_INSTANCE_ID = ? and SE.STEP_NAME = ?`（結合条件は `SE.JOB_EXECUTION_ID = JE.JOB_EXECUTION_ID`） | 各ステップの実行前 |

`VERSION = ?` は、変更前には「コミット間隔（チャンク）ごと、およびステップの開始・終了時」の条件として載っていましたが、推奨の表から外れました。削除の理由は diff に書かれていません。旧推奨に従って `VERSION` にインデックスを作成している場合は、実際の利用状況を確認してから要否を判断してください。

表の最終行の `JE` は `BATCH_JOB_EXECUTION`、`SE` は `BATCH_STEP_EXECUTION` の別名です。各ステップの実行前の検索条件が、`BATCH_STEP_EXECUTION` 単独から2テーブルの結合に変わりました。

`BATCH_JOB_EXECUTION` は条件はそのままで、頻度の説明が「ジョブのリスタートごと」から改められました。

また、インデックスの重複を避けるための注記も追加されています。

- Spring Batch が提供する DDL スクリプトは `BATCH_JOB_INSTANCE` の `JOB_NAME` と `JOB_KEY` に一意制約を宣言しており、多くのデータベースではこの制約がインデックスで裏付けられる
- Oracle 用の DDL スクリプトは、`BATCH_JOB_EXECUTION_PARAMS` の `JOB_EXECUTION_ID` にもインデックスを作成する
- これらのカラムにインデックスを追加する前に、使用しているデータベースの DDL スクリプトを確認する

### diff に含まれていない変更

issue の主題である「外部キーカラム」のサブセクションは、**提供された diff には含まれていません**。PostgreSQL 向けの例や wiki へのリンクも同様です。これらはコメントだけに基づく情報です。追加した PR やコミット、挙げられているカラムやデータベースは、入力情報からは確認できません。

### 業務への影響

diff で確認できるのはドキュメントの変更だけで、DDL スクリプトや Java コードの変更は含まれていません。**この変更によって、既存のメタデータテーブルにインデックスが自動で追加されるわけではありません。**

更新後の表の条件は、ジョブの起動時、リスタート時、各ステップの実行前に使われます。実行履歴が多く溜まった環境でこれらの処理が遅いと感じる場合は、次の流れで見直すとよいでしょう。

1. 使用しているデータベース用の DDL スクリプトと、実環境の既存インデックスを確認する
2. 更新後の表や、[更新後のリファレンスのセクション](https://docs.spring.io/spring-batch/reference/6.1-SNAPSHOT/schema-appendix.html#recommendationsForIndexingMetaDataTables)にある外部キーカラムの記載と照らし合わせ、不足しているインデックスを洗い出す（外部キーカラムの一覧はリンク先で確認する）
3. 一意制約などで作成済みのインデックスとの重複を避け、必要なものだけ追加を検討する
