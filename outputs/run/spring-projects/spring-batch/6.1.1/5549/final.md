*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:16:27に生成されました。*

# スキーマ付録のインデックス推奨事項の表が4.2以降に発行されるクエリと一致していない

## 課題概要

Spring Batch リファレンスのスキーマ付録にある「[Recommendations for Indexing Metadata Tables](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables)」の表が、フレームワークが実際に発行するクエリと一致していない、というドキュメントのバグです。この表を頼りにインデックスを設計すると、役に立たないインデックスを作ったり、検討すべきカラムを見落としたりする可能性があります。修正はドキュメントのみで、バッチの動作は変わりません。ただし、旧表を参考にインデックスを設計した環境では見直しをお勧めします（詳細は「業務への影響と確認点」）。

**補足**

- **メタデータテーブル**: ジョブやステップの実行履歴を保存する `BATCH_` で始まるテーブル群です。`JobRepository` が、`JdbcJobExecutionDao` や `JdbcStepExecutionDao` などの DAO を通じて読み書きします。
- **図と原因の説明に登場するクラス**: `TaskExecutorJobLauncher` は、ジョブを起動するクラスです。`SimpleStepHandler` は、ジョブ内の各ステップの実行を取り仕切る内部クラスです。

issue で指摘された不一致は次の4点です。

| 対象テーブル | 旧表の記載 | 実際のクエリ | 問題点 |
|---|---|---|---|
| `BATCH_STEP_EXECUTION` | `STEP_NAME = ? and JOB_EXECUTION_ID = ?`（各ステップ実行の前） | `BATCH_JOB_EXECUTION` と結合し、`JE.JOB_INSTANCE_ID = ? AND SE.STEP_NAME = ?` で検索 | `JdbcStepExecutionDao` に旧表の Where 句を使うクエリがない |
| `BATCH_STEP_EXECUTION` | `VERSION = ?`（コミット間隔ごと） | `STEP_EXECUTION_ID = ? AND VERSION = ?` | 主キーで1行に絞られるため、`VERSION` のインデックスは役に立たない |
| `BATCH_JOB_EXECUTION_PARAMS` | 記載なし | `JOB_EXECUTION_ID = ?` | ジョブ実行をロードするたびに発行されるのに、表にない |
| `BATCH_JOB_EXECUTION` | `JOB_INSTANCE_ID = ?`（ジョブが再起動されるたび） | Where 句は旧表のとおり | 実際は再起動時に限らず、既存のジョブインスタンスに対する起動のたびに発行される（issue では「軽微」とされている） |

`VERSION` は、同じ行の同時更新を検出する楽観的ロックのためのカラムです。

既存のジョブインスタンスに対してジョブを起動したときに、関係するクエリは次のとおりです。

```plantuml
@startuml
title 既存のジョブインスタンスに対する起動時の主な検索（概略）
participant "TaskExecutorJobLauncher" as L
participant "SimpleStepHandler" as H
participant "JobRepository / DAO" as R
database "メタデータテーブル" as DB

== 起動時 ==
L -> R : インスタンスの全ジョブ実行をロード
R -> DB : BATCH_JOB_EXECUTION\nJOB_INSTANCE_ID = ?
loop ジョブ実行ごと
  R -> DB : BATCH_JOB_EXECUTION_PARAMS\nJOB_EXECUTION_ID = ?
end

== 各ステップ実行の前 ==
loop ステップごと
  H -> R : getLastStepExecution(JobInstance, String)
  R -> DB : BATCH_JOB_EXECUTION と BATCH_STEP_EXECUTION を結合\nJE.JOB_INSTANCE_ID = ? AND SE.STEP_NAME = ?
end
note over L, DB
  issue で言及されたクエリだけを示した概略図
end note
@enduml
```

パラメータの検索はジョブ実行ごとに1回発行されるため、再起動などで同じインスタンスの実行が増えるほど回数も増えます。

## 原因

直接の原因は、DAO が発行するクエリに、ドキュメントの表が追随していなかったことです。issue によると、この表は書かれて以来変更されていません。

代表例は `STEP_NAME = ? and JOB_EXECUTION_ID = ?` の行です。4.2.0 以降、`SimpleStepHandler` は `JobRepository#getLastStepExecution(JobInstance, String)` で最後のステップ実行を検索し、DAO は次の結合クエリを発行します。

```sql
SELECT ...
FROM BATCH_JOB_EXECUTION JE
    JOIN BATCH_STEP_EXECUTION SE ON SE.JOB_EXECUTION_ID = JE.JOB_EXECUTION_ID
WHERE JE.JOB_INSTANCE_ID = ? AND SE.STEP_NAME = ?
```

一方、`VERSION = ?` の行は少し性質が異なります。実際の Where 句（DAO 内の SQL 定数である `UPDATE_STEP_EXECUTION` と `DELETE_STEP_EXECUTION`）は主キーの `STEP_EXECUTION_ID` を含みます。主キーだけで対象が1行に決まるため、`VERSION` にインデックスを追加しても検索は速くなりません。表のタイトルには主キーを除外すると書かれているため、issue はこの行も除外されるべきだと指摘しています。

残りの2点について、ずれが生じた経緯は issue に書かれていません。

## 対応方針

[PR [#5550](https://github.com/spring-projects/spring-batch/issues/5550)](https://github.com/spring-projects/spring-batch/pull/5550) の diff では、`schema-appendix.adoc` のインデックス推奨表を実際のクエリに合わせて書き換え、表の直後に注記（NOTE）を追加しています。変更はこの1ファイルのみで、Java コードや DDL スクリプトは変更されていません。

### 推奨表の変更内容

| 区分 | テーブル | Where 句 | 変更後の頻度の説明 |
|---|---|---|---|
| 変更なし | `BATCH_JOB_INSTANCE` | `JOB_NAME = ? and JOB_KEY = ?` | ジョブが起動されるたび |
| 頻度を修正 | `BATCH_JOB_EXECUTION` | `JOB_INSTANCE_ID = ?` | 既存のジョブインスタンスに対してジョブが起動されるたび（再起動など） |
| 追加 | `BATCH_JOB_EXECUTION_PARAMS` | `JOB_EXECUTION_ID = ?` | ジョブ実行がロードされるたび |
| 追加 | `BATCH_STEP_EXECUTION` | `JOB_EXECUTION_ID = ?` | ジョブ実行がロードされるたび（ステップ実行を紐付けるため） |
| 置換 | `BATCH_JOB_EXECUTION` と `BATCH_STEP_EXECUTION` の結合 | `JE.JOB_INSTANCE_ID = ? and SE.STEP_NAME = ?`（結合条件は `SE.JOB_EXECUTION_ID = JE.JOB_EXECUTION_ID`） | 各ステップ実行の前 |
| 削除 | `BATCH_STEP_EXECUTION` | `VERSION = ?` | － |

「置換」の行は、旧表の `STEP_NAME = ? and JOB_EXECUTION_ID = ?` に代わるものです。`BATCH_STEP_EXECUTION` の `JOB_EXECUTION_ID` の行は、issue の指摘にはなく、diff で追加されたものです。

### 追加された注記

- DDL スクリプトは `BATCH_JOB_INSTANCE` の `JOB_NAME` と `JOB_KEY` に一意制約を宣言しており、ほとんどのデータベースはこれをインデックスで実現する。
- Oracle のスクリプトは、`BATCH_JOB_EXECUTION_PARAMS` の `JOB_EXECUTION_ID` にインデックスも作成する。
- これらのカラムにインデックスを追加する前に、使用するデータベースのスクリプトを確認する。

### 業務への影響と確認点

ドキュメントのみの修正なので、バッチの動作は変わらず、この修正を含むバージョン（マイルストーンは 6.1.1）に上げてもインデックスは自動で追加されません。旧表を参考にインデックスを設計した環境では、次の点を確認するとよいでしょう。

- `BATCH_JOB_EXECUTION_PARAMS` の `JOB_EXECUTION_ID` にインデックスがあるか。インデックスがないと、データ量が増えたときに、既存のジョブインスタンスに対する起動時のパラメータ検索が遅くなる可能性があります。このテーブルには主キーがなく、issue によると、インデックス（`BATCH_JOB_EXEC_PARAMS_IDX`）を作成するのは 6.0.4 以降の Oracle スクリプトだけです（このカラムは [#5360](https://github.com/spring-projects/spring-batch/issues/5360) で扱われていました）。
- `BATCH_STEP_EXECUTION` の `VERSION` に単独のインデックスを作成していないか。作成している場合は、要否を見直す候補になります。
- 各ステップ実行の前に発行される結合クエリで使われるため、次の3カラムにインデックスがあるかを確認する: `BATCH_JOB_EXECUTION.JOB_INSTANCE_ID`、`BATCH_STEP_EXECUTION.JOB_EXECUTION_ID`、`BATCH_STEP_EXECUTION.STEP_NAME`。インデックスがないと、データ量が増えたときに、この検索が遅くなる可能性があります。

実際の効果はデータ量やデータベースによって異なると考えられるため、実行計画などで確かめたうえで判断してください。

### 関連 issue

[#4551](https://github.com/spring-projects/spring-batch/issues/4551)（PR [#5419](https://github.com/spring-projects/spring-batch/issues/5419)、[#5425](https://github.com/spring-projects/spring-batch/issues/5425)）は、同じセクションに外部キーカラムを追加することを求める別の課題です。本 issue は、既存の行がコードと一致していない点を対象としています。

## バグの発生タイミング

- **バグが発生したバージョン**: 4.2.0（`STEP_NAME = ? and JOB_EXECUTION_ID = ?` の行）
- **バグが発生したコミット**: [62a8f441](https://github.com/spring-projects/spring-batch/commit/62a8f441)（BATCH-2716）。最後のステップ実行の検索が結合クエリになった変更です。
- **ほかの3点**: 発生したバージョンとコミットは、issue と diff からは特定できません。
- **不一致が確認されたバージョン**: 6.0.5 と `main`（対象のクエリは両者で同一）
