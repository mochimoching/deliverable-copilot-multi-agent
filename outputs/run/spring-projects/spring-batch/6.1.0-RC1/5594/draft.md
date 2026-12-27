## 課題概要

Issue [#5594](https://github.com/spring-projects/spring-batch/issues/5594) は、`ChunkOrientedStep` でチャンクのトランザクションがコミットされなかったときに、ステップ実行（`StepExecution`）がメモリ上で元に戻らないというバグです。ロールバックが確認されているのにジョブが `FAILED` ではなく `UNKNOWN` になり、通常の再起動ができなくなります。

`ChunkOrientedStep` は、チャンク指向処理を行う Spring Batch 6 のネイティブ実装です。影響は、ステップの書き方によって異なります。

| 書き方 | 使われるエンジン | 同じ失敗を起こしたときの結果 |
|---|---|---|
| `chunk(1).transactionManager(transactionManager)` | ネイティブ（`ChunkOrientedStep`） | `UNKNOWN` になり、再起動できない |
| `chunk(1, transactionManager)` | 互換性用のチャンクエンジン（従来の書き方向け） | `FAILED` になり、正常に再起動できる |

issue の再現手順では、チャンク処理とメタデータ更新が成功した後、`TransactionSynchronization` の `beforeCommit` で `IllegalStateException` をスローします。

- **`TransactionSynchronization`**: Spring のトランザクションの節目に処理を差し込む仕組みです。`beforeCommit` はコミット直前、`afterCompletion` は完了後（コミット、ロールバック、結果不明のいずれか）に呼ばれます。
- **`StepExecution` のバージョン**: メタデータの楽観ロックに使われます。更新時にメモリ上の値と DB の値が食い違うと、`OptimisticLockingFailureException` になります。
- **`FAILED` と `UNKNOWN`**: `FAILED` は失敗が確定した状態で、再起動できます。`UNKNOWN` は結果を確定できない状態を表し、通常の再起動はブロックされます。

なお、メンテナは、この問題は `beforeCommit` の例外に限らない広範なものだとして、issue のタイトルを変更しています。

### 障害の流れ（`beforeCommit` の再現例）

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "StepExecution\n(メモリ)" as Mem
participant "トランザクション" as Tx
database "DB" as DB

note over Mem, DB : 1件目はコミット済み（DBのバージョンは2）
Step -> Tx : 2回目のチャンクを開始
Step -> DB : 業務データを書き込む
Step -> DB : メタデータを更新
Step -> Mem : バージョンが3に進む
Tx -> Tx : beforeCommit で\nIllegalStateException
Tx -> DB : ロールバック
note over DB : バージョンは2に戻る
note over Mem : バージョンは3のまま
Step -> DB : 失敗した状態を保存（バージョン3）
DB --> Step : OptimisticLockingFailureException
note over Step : ジョブは UNKNOWN になり\n通常の再起動ができない
@enduml
```

報告されている環境は、Spring Batch 6.0.5、Spring Framework 7.0.9、Java 17、PostgreSQL 17.11 で、JDBC の `JobRepository` と業務データが `DataSource` と `DataSourceTransactionManager` を共有する構成です。再現には、[スタンドアロンの再現プログラム](https://github.com/AndreaBosmanWork/spring-batch/tree/reproduce/chunk-rollback/spring-batch-rollback-reproducer)が公開されています。

関連する [#5199](https://github.com/spring-projects/spring-batch/issues/5199) と [#5182](https://github.com/spring-projects/spring-batch/issues/5182) は 6.0.2 で解決済みです。今回の失敗は、それらとは別の、処理成功後のメタデータ更新中またはトランザクション完了中という、より後の段階で起きます。

## 原因

トランザクションがロールバックされると DB 上のメタデータは戻りますが、メモリ上の `StepExecution` は戻りません。`beforeCommit` の再現例では、DB のバージョンが 2 に戻る一方、メモリ上は 3 のままになります。そのため、最後のメタデータ保存が次のエラーで失敗します。

```text
org.springframework.dao.OptimisticLockingFailureException:
Attempt to update step execution id=1 with wrong version (3), where current version is 2
```

## 対応方針

issue では、`TaskletStep` のトランザクション完了時のリカバリーに倣う修正案が示されています。ロールバック確認後にメタデータのスナップショットを復元し、読み取り件数とスキップ件数は保持して、結果が不明な場合は再起動を明示的にブロックするというものです（[修正ブランチ](https://github.com/AndreaBosmanWork/spring-batch/tree/fix/chunk-rollback-metadata)）。

PR [#5595](https://github.com/spring-projects/spring-batch/pull/5595) の差分もこの方針に沿っており、issue 本文との矛盾は見当たりません。

### 変更内容

`ChunkOrientedStep` に内部クラス `ChunkTransactionSynchronization` が追加されています。`doExecute` では、各チャンクのトランザクションの最初にこれを登録します。このとき、その時点の `StepExecution` の状態が退避されます。`afterCompletion` での扱いは次のとおりです。

| トランザクションの結果 | 扱い |
|---|---|
| ロールバック確定（メタデータ更新の開始後） | 退避した状態を復元し、ロールバック件数を加算する |
| ロールバック確定（メタデータ更新の開始前） | この追加処理では復元しない |
| 結果不明（`STATUS_UNKNOWN`） | ステータスを `UNKNOWN` に引き上げ、`setTerminateOnly()` で終了を指示する |

- **復元する項目**: バージョン（`null` でない場合）、書き込み件数、フィルター件数、コミット件数、`ExecutionContext`
- **復元せず保持する項目**: 読み取り件数、スキップ件数

### テスト

新規の `ChunkOrientedStepRollbackTests` は、H2 を使い、逐次処理と並行処理の両方で次を確認しています。

- **ロールバック確定の場合**（`beforeCommit` の失敗、ストリーム更新の失敗）
  - チャンクサイズ 3 で 6 件を処理し、2 回目のチャンクを失敗させます。
  - ステータスは `FAILED` になります。
  - 件数は、読み取り 6、書き込み 2、フィルター 1、コミット 1、ロールバック 1 です。
  - 再起動すると `COMPLETED` になります。
- **コミット結果が不明の場合**
  - コミット後に `TransactionSystemException` をスローします。
  - ステータスは `UNKNOWN` のままで、再起動は `JobRestartException` になります。

### 利用者への影響

修正により、ロールバックが確定した失敗は、最後にコミットされたチェックポイントから再起動できるようになります。一方、**コミット結果が不明な場合は、修正後も `UNKNOWN` のままで再起動できません**。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.5 と、main ブランチの 6.1.0-SNAPSHOT で再現が報告されています。最初に発生したバージョンは、入力情報からは特定できません。
- **バグが発生したコミット**: 混入コミットは入力情報からは特定できません。参考として、main で再現が確認された時点のコミットは [`de91ffcaccf887c32f86b683d9430ff2329e4818`](https://github.com/spring-projects/spring-batch/commit/de91ffcaccf887c32f86b683d9430ff2329e4818) です（混入コミットではありません）。

issue のマイルストーンは 6.1.0-RC1 で、6.0.x へのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いています。
