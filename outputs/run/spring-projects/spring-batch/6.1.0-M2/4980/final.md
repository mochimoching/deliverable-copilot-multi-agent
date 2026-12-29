*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:56:50に生成されました。*

# MongoDBジョブリポジトリにカスタムコレクションプレフィックスのサポートを追加

## 課題概要

MongoDBをジョブリポジトリに使う場合に、メタデータを保存するコレクション名のプレフィックスを変更できるようにしてほしい、という機能追加の要望です（[#4980](https://github.com/spring-projects/spring-batch/issues/4980)）。

**ジョブリポジトリのメタデータとは**: ジョブやステップの実行履歴、ステータス、`ExecutionContext` などの情報です。Spring Batchはこれを使って、再実行の可否や再開位置を判断します。MongoDB版では、RDBのテーブルに相当する「コレクション」に保存されます。

JDBC版とMongoDB版には、次の差がありました。

| ジョブリポジトリ | 設定アノテーション | プレフィックスの指定 |
|---|---|---|
| JDBC版 | `@EnableJdbcJobRepository` | `tablePrefix` で指定できる |
| MongoDB版 | `@EnableMongoJobRepository` | 指定できない（今回 `collectionPrefix` を追加） |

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

[PR [#5031](https://github.com/spring-projects/spring-batch/issues/5031)](https://github.com/spring-projects/spring-batch/pull/5031) で、コレクション名を「プレフィックス＋基本名」で組み立てる方式に変更されました。既定値は従来と同じ `BATCH_` なので、プレフィックスを指定しない標準構成では、コレクション名は変わりません。この変更は 6.1.0-M2（6.1系のマイルストーン版）に含まれます。

### プレフィックスの指定方法

| 設定スタイル | 指定方法 |
|---|---|
| アノテーション | `@EnableMongoJobRepository` に追加された `collectionPrefix` 属性を指定する |
| 設定クラスの継承 | `MongoDefaultBatchConfiguration` に追加された `getCollectionPrefix()` をオーバーライドする |
| ファクトリの直接利用 | `MongoJobRepositoryFactoryBean` の `setCollectionPrefix()` を呼ぶ |

プレフィックスに `null` は指定できません。6.0で非推奨になった `MongoJobExplorerFactoryBean` にも、同様の `setCollectionPrefix()` が追加されました。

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

### 利用時・アップグレード時の注意点

- **コレクションの事前準備**: プレフィックスを `MYAPP_` に変える場合は、`MYAPP_SEQUENCES` に、`_id` が `MYAPP_JOB_INSTANCE_SEQ`、`MYAPP_JOB_EXECUTION_SEQ`、`MYAPP_STEP_EXECUTION_SEQ` のドキュメント（`count` はLong型の初期値）を事前に登録する必要があります。ドキュメントがないとIDを採番できず、ジョブの起動に失敗します。採番処理は既存ドキュメントの更新だけを行い、なければ作る動作をしないためです。なお、これらを自動作成する処理や具体的な準備手順は、参照したissueとdiffからは確認できません。
- **`MongoSequenceIncrementer` を自分で生成している場合**: 従来からある2引数のコンストラクタも、渡した名前の先頭に `BATCH_` を付けるようになりました。`"BATCH_JOB_INSTANCE_SEQ"` を渡しているコードでは、シーケンス名が `BATCH_BATCH_JOB_INSTANCE_SEQ` になります。この名前のドキュメントは通常存在しないため、採番に失敗し、ジョブを起動できなくなります。プレフィックスを使わない場合でも、アップグレード前にコードの確認が必要です。`"JOB_INSTANCE_SEQ"` のように、プレフィックスを除いた名前を渡す必要があります。
- **独自のインクリメンター（IDを採番する部品。標準では `MongoSequenceIncrementer`）を設定している場合**: DAOにインクリメンターを明示的に設定すると、その後でプレフィックスを変えても置き換えられません。`new MongoSequenceIncrementer(mongoOperations, "JOB_INSTANCE_SEQ", "MYAPP_")` のように、3引数のコンストラクタで同じプレフィックスを渡してください。
- **既存データの移行**: プレフィックスを変えたときに既存のコレクションを移行する処理も見当たりません。運用中に変更すると、以前の実行履歴が参照されなくなると考えられます。そのため、変更前に失敗したジョブを途中から再開できず、完了済みのジョブも同じパラメータで再び実行できてしまいます。運用中の環境では安易に変更しないでください。

### 内部の仕組み

アノテーションで指定した値は `BatchRegistrar` が `MongoJobRepositoryFactoryBean` に渡し、ファクトリから各DAO（`MongoJobInstanceDao`、`MongoJobExecutionDao`、`MongoStepExecutionDao`、`MongoExecutionContextDao`）と採番処理（`MongoSequenceIncrementer`）に渡されます。各DAOは新設の基底クラス `AbstractMongoBatchMetadataDao` でプレフィックスを保持し、採番処理とともに「プレフィックス＋基本名」で名前を組み立てます。

参照したdiffは一部が省略されているため、テストやドキュメントの変更は確認できていません。
