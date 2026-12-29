## 課題概要

MongoDBをジョブリポジトリに使う場合に、メタデータを保存するコレクション名のプレフィックスを変更できるようにしてほしい、という機能追加の要望です（[#4980](https://github.com/spring-projects/spring-batch/issues/4980)）。

**ジョブリポジトリのメタデータとは**: ジョブやステップの実行履歴、ステータス、`ExecutionContext` などの情報です。Spring Batchはこれを使って、再実行の可否や再開位置を判断します。MongoDB版では、RDBのテーブルに相当する「コレクション」に保存されます。

JDBC版とMongoDB版には、次の差がありました。

| ジョブリポジトリ | 設定アノテーション | プレフィックスの指定 |
|---|---|---|
| JDBC版 | `EnableJdbcJobRepository` | `tablePrefix` で指定できる |
| MongoDB版 | `EnableMongoJobRepository` | 指定できない（今回 `collectionPrefix` を追加） |

issueでは、プレフィックスを指定できる利点として次の3点が挙げられています。

- **複数アプリケーションのサポート**: 例えば、同じデータベースを使う複数のバッチアプリケーションで、メタデータの保存先を分けられる
- **環境の分離**: 例えば、データベースを共有する検証環境同士で、実行履歴が混ざるのを防げる
- **コレクション管理の容易化**: どのコレクションがどの用途のものか、名前で区別しやすくなる

これまでも `MongoJobRepositoryFactoryBean` といくつかのDAOクラスを変更すれば回避はできましたが、組み込みの機能として提供されることが望まれていました。

## 原因

不具合ではなく、機能の不足によるものです。diffの変更前のコードでは、名前が次のように固定されており、外から変更する手段がありませんでした。

- `MongoJobInstanceDao` などの各DAOが、`BATCH_JOB_INSTANCE` のようなコレクション名やシーケンス名を定数として持っていた
- `MongoSequenceIncrementer` が、採番に使うコレクション名 `BATCH_SEQUENCES` を直接記述していた

**`MongoSequenceIncrementer` とは**: ジョブインスタンスなどのIDを採番するクラスです。シーケンス用コレクションに置かれた、シーケンス名を `_id` とするドキュメントの `count` を1ずつ増やして、連番を得ます。

## 対応方針

[PR #5031](https://github.com/spring-projects/spring-batch/pull/5031) で、コレクション名を「プレフィックス＋基本名」で組み立てる方式に変更されました。既定値は従来と同じ `BATCH_` なので、プレフィックスを指定しない標準構成では、コレクション名は変わりません。

### プレフィックスの指定方法

| 設定スタイル | 指定方法 |
|---|---|
| アノテーション | `EnableMongoJobRepository` に追加された `collectionPrefix` 属性を指定する |
| 設定クラスの継承 | `MongoDefaultBatchConfiguration` に追加された `getCollectionPrefix()` をオーバーライドする |
| ファクトリの直接利用 | `MongoJobRepositoryFactoryBean` の `setCollectionPrefix()` を呼ぶ |

アノテーションの場合は、次のように指定します（`MYAPP_` は説明用の例です）。

```java
@EnableBatchProcessing
@EnableMongoJobRepository(collectionPrefix = "MYAPP_")
public class BatchConfig {
}
```

指定したプレフィックスは、コレクション名だけでなくシーケンス名にも付きます。

| 種類 | 既定（`BATCH_`） | `MYAPP_` を指定した場合 |
|---|---|---|
| コレクション | `BATCH_JOB_INSTANCE` | `MYAPP_JOB_INSTANCE` |
| コレクション | `BATCH_JOB_EXECUTION` | `MYAPP_JOB_EXECUTION` |
| コレクション | `BATCH_STEP_EXECUTION` | `MYAPP_STEP_EXECUTION` |
| コレクション | `BATCH_SEQUENCES` | `MYAPP_SEQUENCES` |
| シーケンス名（`_id` の値） | `BATCH_JOB_INSTANCE_SEQ` | `MYAPP_JOB_INSTANCE_SEQ` |
| シーケンス名（`_id` の値） | `BATCH_JOB_EXECUTION_SEQ` | `MYAPP_JOB_EXECUTION_SEQ` |
| シーケンス名（`_id` の値） | `BATCH_STEP_EXECUTION_SEQ` | `MYAPP_STEP_EXECUTION_SEQ` |

### 内部の仕組み

- **共通の基底クラス**: 新設の `AbstractMongoBatchMetadataDao` が、既定値 `BATCH_` と、指定されたプレフィックスを保持します。`null` は指定できません。
- **DAO**: `MongoJobInstanceDao`、`MongoJobExecutionDao`、`MongoStepExecutionDao`、`MongoExecutionContextDao` がこの基底クラスを継承し、組み立てたコレクション名で読み書きするようになりました。
- **採番**: `MongoSequenceIncrementer` に、プレフィックスを受け取る3引数のコンストラクタが追加されました。
- **設定の受け渡し**: `BatchRegistrar` がアノテーションの値を `MongoJobRepositoryFactoryBean` に渡し、ファクトリが各DAOに設定します。6.0で非推奨になった `MongoJobExplorerFactoryBean` にも、同様の `setCollectionPrefix()` が追加されました。

アノテーションで指定した場合の流れは次のとおりです。

```plantuml
@startuml
participant "@EnableMongoJobRepository" as A
participant "BatchRegistrar" as R
participant "MongoJobRepositoryFactoryBean" as F
participant "各Mongo DAO" as D
database "MongoDB" as M

R -> A : collectionPrefix を取得
A --> R : "MYAPP_"
R -> F : collectionPrefix プロパティを設定
F -> D : setCollectionPrefix("MYAPP_")
D -> D : プレフィックス＋基本名で\nコレクション名を組み立て
== ジョブ実行時 ==
D -> M : MYAPP_JOB_INSTANCE などを読み書き
@enduml
```

### 利用時・アップグレード時の注意点

- **`MongoSequenceIncrementer` を自分で生成している場合**: 従来からある2引数のコンストラクタも、渡した名前の先頭に `BATCH_` を付けるようになりました。`"BATCH_JOB_INSTANCE_SEQ"` を渡しているコードでは、シーケンス名が `BATCH_BATCH_JOB_INSTANCE_SEQ` になります。`"JOB_INSTANCE_SEQ"` のように、プレフィックスを除いた名前を渡す必要があります。
- **独自のインクリメンターを設定している場合**: DAOにインクリメンターを明示的に設定すると、その後でプレフィックスを変えても置き換えられません。採番側のプレフィックスは、自分でそろえる必要があります。
- **コレクションの事前準備**: 確認できた範囲のdiffには、指定したプレフィックスでコレクションやシーケンスの初期データを自動作成する処理は見当たりません。事前に用意する必要があると推測されますが、手順は入力からは確認できません。
- **既存データの移行**: プレフィックスを変えたときに既存のコレクションを移行する処理も見当たりません。運用中に変更すると、以前の実行履歴が参照されなくなると考えられます。

### issueとdiffの比較

issueが求めた `EnableMongoJobRepository` への `collectionPrefix` の追加は、diffの内容と一致しており、確認できた範囲に齟齬はありません。`MongoDefaultBatchConfiguration` と `MongoJobExplorerFactoryBean` への対応、シーケンス名へのプレフィックス付与はissueに明記がなく、実装時に広げられた範囲です。

なお、参照したdiffは `MongoJobRepositoryFactoryBean` の途中で切り詰められています。それ以降の変更や、テスト・ドキュメントの変更の有無は確認できていません。
