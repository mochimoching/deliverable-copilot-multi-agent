*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:14:07に生成されました）*

# スキーマ付録のインデックス推奨事項の表が4.2以降に発行されるクエリと一致していない

**Issue番号**: #5549
**状態**: closed | **作成者**: benelog | **作成日**: 2026-09-19
**ラベル**: in: documentation, type: bug
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5549

## 内容

[Recommendations for Indexing Metadata Tables](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables)セクションには、ユーザーがどのカラムにインデックスを作成するかを判断できるように、DAO実装が使用する`WHERE`句が記載されています。この表は書かれて以来変更されておらず、`JdbcStepExecutionDao`と`JdbcJobExecutionDao`のクエリともはや一致していません。6.0.5と`main`に対して確認しましたが、以下のクエリは両者で同一です。

## コードと一致しない行

### `BATCH_STEP_EXECUTION`、`STEP_NAME = ? and JOB_EXECUTION_ID = ?`、「Before each step execution」（各ステップ実行の前）

`JdbcStepExecutionDao`のクエリで、この句を使用しているものはありません。4.2.0（コミット 62a8f441、BATCH-2716）以降、`SimpleStepHandler`は`JobRepository#getLastStepExecution(JobInstance, String)`を通じて最後のステップ実行を検索し、DAOは結合（join）を実行します。`countStepExecutions`（4.3.0、コミット b50c665f）も同じ結合を使用しています。

```sql
SELECT ...
FROM BATCH_JOB_EXECUTION JE
    JOIN BATCH_STEP_EXECUTION SE ON SE.JOB_EXECUTION_ID = JE.JOB_EXECUTION_ID
WHERE JE.JOB_INSTANCE_ID = ? AND SE.STEP_NAME = ?
```

したがって、各ステップ実行の前にアクセスされるカラムは、`BATCH_JOB_EXECUTION.JOB_INSTANCE_ID`、`BATCH_STEP_EXECUTION.JOB_EXECUTION_ID`（結合カラム）、および`BATCH_STEP_EXECUTION.STEP_NAME`です。

### `BATCH_STEP_EXECUTION`、`VERSION = ?`、「On commit interval」（コミット間隔ごと）

実際の句は`STEP_EXECUTION_ID = ? AND VERSION = ?`です（`UPDATE_STEP_EXECUTION`と`DELETE_STEP_EXECUTION`）。主キーによってすでに1行に絞り込まれるため、`VERSION`へのインデックスは役に立ちません。表のタイトルには主キーは除外されると書かれており、この行も同じ理由で除外されるべきです。

### `BATCH_JOB_EXECUTION_PARAMS`、`JOB_EXECUTION_ID = ?`が欠落している

`JdbcJobExecutionDao#getJobExecution(long)`は、ジョブ実行がロードされるたびに`FIND_PARAMS_FROM_ID`でパラメータをロードします。既存のジョブインスタンスに対する起動では、`TaskExecutorJobLauncher`がそのインスタンスのすべての実行をロードするため、このクエリは実行ごとに1回実行されます。このテーブルには主キーがなく、これは [#5360](https://github.com/spring-projects/spring-batch/issues/5360) で扱われていたカラムです。6.0.4以降、Oracleスクリプトはこのカラムに対して`BATCH_JOB_EXEC_PARAMS_IDX`を作成しますが、他のスクリプトは作成せず、付録にもその記載がありません。

### `BATCH_JOB_EXECUTION`、`JOB_INSTANCE_ID = ?`、「Every time a job is restarted」（ジョブが再起動されるたび）

`GET_LAST_JOB_EXECUTION_ID`と`GET_JOB_EXECUTION_IDS_BY_INSTANCE_ID`については依然として正確ですが、`TaskExecutorJobLauncher`は再起動時だけでなく、既存のジョブインスタンスに対する起動のたびに両方を実行します。上記の行と比べると軽微です。

## 関連

[#4551](https://github.com/spring-projects/spring-batch/issues/4551) は、このセクションに外部キーカラムを追加することを求めています（PR [#5419](https://github.com/spring-projects/spring-batch/issues/5419) と [#5425](https://github.com/spring-projects/spring-batch/issues/5425)）。この課題は既存の行がコードと一致していないことに関するものなので、別の課題としました。表を更新するPRを提出する予定です。


## コメント

### コメント 1 by benelog (2026-09-19)

PR: https://github.com/spring-projects/spring-batch/pull/5550
